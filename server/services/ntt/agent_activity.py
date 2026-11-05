"""Public agent contributions from completed receipts, never private reasoning."""
import json

NAMES = {
    'design': 'Solution Architect', 'solution-advice': 'Solution Advisor',
    'rfp-technical': 'Technical & serviceability',
    'rfp-commercial': 'Commercial & eligibility',
    'rfp-contract-delivery': 'Legal & delivery', 'rfp-advice': 'RFP Advisor',
}


def notes_schema(references):
    ids = [p['id'] for p in (references or {}).get('passages', [])]
    return {'type': 'array', 'maxItems': 6 if ids else 0, 'items': {
        'type': 'object', 'additionalProperties': False,
        'properties': {'source_id': {'type': 'string', **({'enum': ids} if ids else {})},
                       'effect': {'type': 'string', 'enum': ['alignment', 'gap', 'conflict', 'question']},
                       'summary': {'type': 'string', 'maxLength': 500}},
        'required': ['source_id', 'effect', 'summary']}}


def validate_notes(notes, references):
    passages = {p['id']: p for p in (references or {}).get('passages', [])}
    if not isinstance(notes, list) or len(notes) > 18:
        raise ValueError('Context findings exceeded their limit.')
    result = []
    for note in notes:
        if not isinstance(note, dict) or set(note) not in ({'source_id', 'effect', 'summary'}, {'source_id', 'effect', 'summary', 'area'}):
            raise ValueError('Invalid context finding.')
        if 'area' in note and note['area'] not in ('Eligibility','Technical','Serviceability','Commercial','Legal','Delivery'):
            raise ValueError('Invalid context finding area.')
        source = passages.get(note['source_id'])
        if not source or note['effect'] not in ('alignment', 'gap', 'conflict', 'question') or not isinstance(note['summary'], str) or not 1 <= len(note['summary']) <= 500:
            raise ValueError('Context finding has an unavailable source.')
        result.append({**note, **{k: source[k] for k in ('document_id', 'title', 'scope', 'version', 'location')}, 'excerpt': source['text']})
    return result


def contributions(state, events):
    """Read only final model outputs and their recorded dispatch/completion events."""
    run = state['run']; messages = run['frames'][0]['messages']
    references = {}
    for entry in run.get('ntt_context', []):
        try: references = json.loads(entry['content']).get('reference_context', {})
        except (ValueError, TypeError): continue
        if references: break
    dispatched = {e['data'].get('agent') for e in events if e['kind'] == 'model.started'}
    outputs = []
    delegated = {m['call_id']: m['call']['arguments']['agent'] for m in messages
                 if m.get('call', {}).get('name') == 'harness_delegate'}
    if delegated:
        outputs = [(delegated[m['call_id']], m['content']) for m in messages
                   if m['role'] == 'tool' and m.get('call_id') in delegated]
    else:
        outputs = [(state['agent_id'], messages[-1]['content'])]
    result = []
    for agent, content in outputs:
        if agent not in dispatched: continue
        try: value = json.loads(content)
        except (ValueError, TypeError): value = {'message': content}
        if not isinstance(value, dict): value = {'message': str(value)}
        findings = value.get('clauses', [])
        samples = [{'title': r['title'], 'source_id': r['source_id'], 'area': r['area']}
                   for r in findings[:8] if all(k in r for k in ('title', 'source_id', 'area'))]
        completed = [e['data'] for e in events if e['kind'] == 'model.completed' and e['data'].get('agent') == agent]
        # References are independently checked; unrecognised citations never reach the UI.
        notes = validate_notes(value.get('context_notes', []), references)
        proposal=value.get('proposal')
        if isinstance(proposal,dict):
            summary=f"Proposed {len(proposal.get('facts', []))} requirement updates · {len(proposal.get('components', []))} component additions · {len(proposal.get('node_updates', []))} component changes"
        else:
            summary=str(value.get('message') or f"Extracted {len(findings)} findings and {len(value.get('facts', []))} source facts.")[:300]
        result.append({'id': agent, 'name': NAMES.get(agent, agent), 'status': 'complete',
                       'seconds': round(sum(e.get('elapsed_seconds', 0) for e in completed), 2),
                       'finding_count': len(findings), 'fact_count': len(value.get('facts', [])),
                       'summary': summary,
                       'findings': samples, 'context_notes': notes})
    return result


def combine(runs):
    """Compact persisted section receipts into one card per actual agent."""
    combined = {}
    for run in runs:
        for agent in run.get('contributions', []):
            card = combined.setdefault(agent['id'], {**agent, 'sections': 0, 'seconds': 0, 'finding_count': 0, 'fact_count': 0, 'findings': [], 'context_notes': []})
            card['sections'] += 1; card['seconds'] += agent.get('seconds', 0)
            card['finding_count'] += agent.get('finding_count', 0); card['fact_count'] += agent.get('fact_count', 0)
            for key, limit in (('findings', 8), ('context_notes', 12)):
                for item in agent.get(key, []):
                    if item not in card[key] and len(card[key]) < limit: card[key].append(item)
    for card in combined.values():
        card['seconds'] = round(card['seconds'], 2)
        card['summary'] = f"{card['finding_count']} findings · {card['fact_count']} source facts · {card['sections']} {'section' if card['sections']==1 else 'sections'}"
    return list(combined.values())
