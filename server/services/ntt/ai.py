"""NTT adapter for the shared durable agent harness. Domain services retain authority."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import os
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from services.platform import workspaces as w


@dataclass(frozen=True)
class Scope:
    user: str
    org: str
    workspace: str
    role: str
    subject: str
    revision: int


_scope = ContextVar('ntt_ai_scope', default=None)


@contextmanager
def bound(scope):
    token = _scope.set(scope)
    try:
        yield
    finally:
        _scope.reset(token)


def scope():
    value = _scope.get()
    if value is None:
        raise w.Forbidden('AI execution requires an authorised workspace and revision.')
    return value


@lru_cache(maxsize=1)
def engine():
    from sqlalchemy import create_engine, event
    from sqlalchemy.engine import URL
    dedicated = os.getenv('NTT_AGENT_DATABASE_URL')
    if not dedicated and os.getenv('AURORA_ENV') == 'production':
        raise RuntimeError('Configure NTT_AGENT_DATABASE_URL with the restricted agent-ledger login.')
    url = dedicated or URL.create('postgresql+psycopg2', username=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'],
                                  host=os.environ['POSTGRES_HOST'], port=int(os.environ['POSTGRES_PORT']), database=os.environ['POSTGRES_DB'])
    result = create_engine(url, hide_parameters=True, pool_pre_ping=True, pool_size=3, max_overflow=3)
    if dedicated:
        from pandita_harness.agent.storage import check_role
        try:
            check_role(result)
        except Exception:
            result.dispose()
            raise
    else:
        @event.listens_for(result, 'connect')
        def role(connection, _):
            with connection.cursor() as cur:
                cur.execute('SET ROLE ntt_agent_runtime')
            connection.commit()
    return result


SPECIALISTS = {
    'rfp-technical': ('Technical', 'Serviceability'),
    'rfp-commercial': ('Commercial', 'Eligibility'),
    'rfp-contract-delivery': ('Legal', 'Delivery'),
}


class PlatformProvider:
    """Reuse AgentFabric model credentials, with runtime-controlled RFP delegation."""
    def __init__(self, schemas, *, temperature=0.2, delegated=False, model_factory=None, audit=None):
        self.schemas, self.temperature, self.delegated = schemas, temperature, delegated
        self.model_factory = model_factory
        self.audit = audit

    async def generate(self, model, instructions, messages, tools, max_tokens, request_timeout):
        from pandita_harness.agent.contracts import ModelResult, Call
        if self.delegated and model.model_ref == 'rfp-coordinator':
            completed = [m for m in messages if m['role']=='tool']
            if len(completed) < len(SPECIALISTS):
                name = list(SPECIALISTS)[len(completed)]
                return ModelResult(call=Call(name='harness_delegate', arguments={'agent':name,'task':'Extract the source-grounded findings for your assigned areas from the bound RFP snapshot. Do not approve anything.'}), input_tokens=0, output_tokens=0)
            parts = [json.loads(m['content']) for m in completed]
            # Code owns consolidation; specialists cannot hide another specialist's findings.
            merged = {'clauses':[], 'facts':[]}
            if any('context_notes' in part for part in parts):merged['context_notes']=[]
            for part in parts:
                for key in merged:
                    for item in part.get(key,[]):
                        if item not in merged[key]:merged[key].append(item)
            return ModelResult(text=json.dumps(merged), input_tokens=0, output_tokens=0)
        if self.model_factory is None:
            from chat.backend.agent.providers import create_chat_model
            factory = create_chat_model
        else:factory = self.model_factory
        schema = self.schemas.get(model.model_ref)
        options = {'model_kwargs':{'response_format':{'type':'json_schema','json_schema':{'name':'ntt_'+model.model_ref.replace('-','_'),'strict':True,'schema':schema}}}} if schema else {}
        import httpx
        conversation = [('system',instructions)] + [('human' if m['role']=='user' else 'assistant',m.get('content','')) for m in messages if m['role']!='tool']
        started=time.monotonic()
        if self.audit:
            self.audit('request',{'agent':model.model_ref,'model':model.model_name,'provider':'openrouter',
                'temperature':self.temperature,'max_output_tokens':max_tokens,'timeout_seconds':request_timeout,
                'messages':[{'role':r,'content':c} for r,c in conversation],'output_schema':schema})
        try:
            # SDK retries are disabled: every actual provider attempt has its own receipt.
            async with httpx.AsyncClient(timeout=request_timeout) as client:
                configured = factory(model.model_name, provider_mode='openrouter', temperature=self.temperature, streaming=False,
                                     max_tokens=max_tokens, request_timeout=request_timeout, max_retries=0,http_async_client=client,
                                     **({'reasoning_effort':'none'} if 'gpt-5' in model.model_name else {}), **options)
                response = await configured.ainvoke(conversation)
            usage = getattr(response,'usage_metadata',None) or response.response_metadata.get('token_usage',{}) or {}
            from pandita_harness.governance.context import token_upper_bound
            def count(key,alternate,fallback):
                value=usage.get(key,usage.get(alternate))
                return (value,True) if type(value) is int and value>=0 else (token_upper_bound(fallback),False)
            inputs,exact_in=count('input_tokens','prompt_tokens',conversation)
            outputs,exact_out=count('output_tokens','completion_tokens',response.content)
            cache_details=usage.get('input_token_details') or usage.get('prompt_tokens_details') or {}
            cached=cache_details.get('cache_read',cache_details.get('cached_tokens',0))
            reasoning_details=usage.get('output_token_details') or usage.get('completion_tokens_details') or {}
            reasoning=reasoning_details.get('reasoning',reasoning_details.get('reasoning_tokens',0))
            cached=cached if type(cached) is int and cached>=0 else 0
            reasoning=reasoning if type(reasoning) is int and reasoning>=0 else 0
            if self.audit:
                self.audit('response',{'agent':model.model_ref,'model':model.model_name,'response':response.content,
                    'finish_reason':response.response_metadata.get('finish_reason'),'input_tokens':inputs,'output_tokens':outputs,
                    'cached_tokens':cached,'reasoning_tokens':reasoning,'usage_source':'provider_reported' if exact_in and exact_out else 'estimated',
                    'seconds':round(time.monotonic()-started,3)})
            if not isinstance(response.content,str) or not response.content.strip() or response.response_metadata.get('finish_reason')=='length':
                raise ValueError('The model did not complete its response.')
            return ModelResult(text=response.content,input_tokens=inputs,output_tokens=outputs,cached_tokens=cached,reasoning_tokens=reasoning)
        except (Exception,asyncio.CancelledError) as exc:
            if self.audit:self.audit('failure',{'agent':model.model_ref,'model':model.model_name,'error_type':type(exc).__name__,'seconds':round(time.monotonic()-started,3)})
            logging.getLogger(__name__).warning('NTT provider failed task=%s error_type=%s',model.model_ref,type(exc).__name__)
            raise



async def complete(purpose, messages, *, schema=None, max_tokens=6000, timeout=60, temperature=0.2, delegated=False):
    """Run a bounded, revision-bound task through the real shared Runner and ledger."""
    from pandita_harness.agent.contracts import Agent, Model, Settings, CreateSession, Turn
    from pandita_harness.agent.runner import Runner
    from pandita_harness.agent.storage import Store
    from pandita_harness.governance.context import Capacity, token_upper_bound
    from pandita_harness.contracts import content_digest
    from chat.backend.agent.llm import ModelConfig
    identity = scope()
    from services.platform.governance import require_unintegrated
    require_unintegrated(identity.user, identity.org)
    system = '\n'.join(content for role,content in messages if role=='system')
    context = [{'role':'user' if role=='human' else role,'content':content} for role,content in messages if role!='system']
    if len(system)>16384 or len(json.dumps(context).encode())>500_000:
        raise ValueError('The task exceeds the supported context size. Narrow the request.')
    root = 'rfp-coordinator' if delegated else purpose
    names = [root, *SPECIALISTS] if delegated else [root]
    from copy import deepcopy
    schemas = {name:deepcopy(schema) for name in names}
    if delegated and schema:
        if 'context_notes' in schemas[root]['properties']:schemas[root]['properties']['context_notes']['maxItems']=18
        for name in SPECIALISTS:
            schemas[name]['properties']['clauses']['maxItems']=120
            clause_properties=schemas[name]['properties']['clauses']['items']['properties']
            if 'area' in clause_properties:clause_properties['area']['enum']=list(SPECIALISTS[name])
            if 'context_notes' in schemas[name]['properties']:
                schemas[name]['properties']['context_notes']['items']['properties']['area']['enum']=list(SPECIALISTS[name])
    capacity = Capacity(profile='ntt-evidence-v1',context_tokens=256_000,output_tokens=max_tokens,safety_tokens=2048)
    agents=[]
    for name in names:
        instruction=system
        if name in SPECIALISTS:
            instruction += '\nExtract ONLY these areas: '+', '.join(SPECIALISTS[name])+'. '+('Extract all explicitly supported metadata facts.' if name=='rfp-technical' else 'Return an empty facts array; the technical specialist owns metadata extraction.')
        agents.append(Agent(id=name,instructions=instruction,model=name,native_tools=(),delegates=tuple(SPECIALISTS) if name==root and delegated else (),
                            capacity=capacity,max_steps=9 if delegated else 2,max_tokens=1_000_000,max_seconds=timeout*len(SPECIALISTS)+15 if delegated else timeout,
                            output_schema=schemas[name],max_repairs=1 if purpose=='design' else 0))
    settings=Settings(tenant_id=uuid5(NAMESPACE_URL,'ntt-org:'+identity.org),workspace_id=UUID(identity.workspace),
                      issuer='agentfabric-internal',jwks_file=Path('/unused-internal-adapter'),policy_file=Path('/unused-internal-adapter'),
                      models=tuple(Model(model_ref=name,model_name=ModelConfig.MAIN_MODEL,base_url='https://openrouter.ai/api/v1',api_key_env='OPENROUTER_API_KEY',request_timeout_seconds=timeout) for name in names),agents=tuple(agents))
    store=Store(engine(),settings)
    def authorize(actor, action):
        from services.platform.governance import require_unintegrated
        if action != 'session:cancel':
            require_unintegrated(identity.user, identity.org)
        if actor!=identity.user or action not in {'session:create','session:cancel',*(f'agent:{name}' for name in names)}:
            raise w.Forbidden('The requested AI capability is not permitted.')
        from . import service
        with w.transaction(identity.user,identity.org) as (cur,manager):
            wid=service.workspace(cur,identity.user,identity.org,manager,lock=False)
            role,_=service.access(cur,identity.user,identity.org,wid,identity.role)
            if wid!=identity.workspace or role=='customer':raise w.Forbidden('AI workspace access changed.')
    class BoundRunner(Runner):
        def context(self,row,agent):
            instruction,items,tools,omitted=super().context(row,agent)
            evidence=row['state']['run']['ntt_context']
            items=[*evidence,*items]
            estimated=token_upper_bound({'instructions':instruction,'messages':items,'tools':tools})+max_tokens+2048
            if estimated>capacity.context_tokens:
                logging.getLogger(__name__).warning('NTT context exceeds budget task=%s estimated=%s limit=%s',purpose,estimated,capacity.context_tokens)
                raise ValueError('Active evidence exceeds the model context budget.')
            return instruction,items,tools,omitted
    ident=uuid4()
    from .ai_audit import recorder
    runner=BoundRunner(store,PlatformProvider(schemas,temperature=temperature,delegated=delegated,audit=recorder(store,ident)),authorize=authorize)
    row=runner.create(CreateSession(command_id=ident,agent_id=root,title=f'{purpose} · {identity.subject}'[:160]),identity.user)
    row=runner.turn(ident,Turn(command_id=uuid4(),expected_revision=row['revision'],text='Complete this task using the bound source snapshot; return the required response.'),identity.user)
    with store.transaction() as conn:
        row=store.get(ident,conn,lock=True)
        row['state']['run']['ntt_context']=context
        row['state']['ntt_binding']={'subject':identity.subject,'revision':identity.revision,'context_digest':content_digest(context),'purpose':purpose}
        store.save(conn,row,'context.bound',identity.user,row['state']['ntt_binding'])
    try:
        await runner.tick(ident)
    except asyncio.CancelledError:
        from pandita_harness.agent.contracts import Command
        latest=store.get(ident)
        runner.cancel(ident,Command(command_id=uuid4(),expected_revision=latest['revision']),identity.user)
        raise
    row=store.get(ident)
    if row['state']['status']!='completed':
        raise w.Conflict('The assistant could not finish this task. Your saved design has not changed; retry the request.')
    content=row['state']['run']['frames'][0]['messages'][-1]['content']
    events=store.events(ident)
    from .agent_activity import contributions
    activity=contributions(row['state'],events)
    trace=[{'step':e['revision'],'event':e['kind'],'agent':e['data'].get('agent')} for e in events if e['kind'] in ('agent.delegated','model.started','model.completed','run.failed')]
    return SimpleNamespace(content=content,response_metadata={'finish_reason':'stop','harness':{'session_id':str(ident),'purpose':purpose,'trace':trace,'contributions':activity,'revision':identity.revision}})


def invoke(purpose,messages,**options):
    return asyncio.run(complete(purpose,messages,**options))
