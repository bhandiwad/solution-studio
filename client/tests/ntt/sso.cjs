const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const file=path.resolve(__dirname,'../../src/lib/enterprise-sso.ts');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const mod=new Module(file);mod._compile(compiled,file);const {enterpriseProviders}=mod.exports;
test('OIDC is disabled unless configured and maps only provisioned issuer subjects',async()=>{
 const keys=['ENTERPRISE_OIDC_ISSUER','ENTERPRISE_OIDC_CLIENT_ID','ENTERPRISE_OIDC_CLIENT_SECRET','ENTERPRISE_OIDC_IDENTITIES','ENTERPRISE_OIDC_GROUP_POLICY'];const previous=Object.fromEntries(keys.map(k=>[k,process.env[k]]));
 try{
  for(const k of keys)delete process.env[k];
  const resolve=async()=>({role:'viewer',orgId:'ntt',orgName:'NTT',mustChangePassword:false});
  assert.deepEqual(enterpriseProviders(resolve),[]);
  process.env.ENTERPRISE_OIDC_ISSUER='http://untrusted';assert.throws(()=>enterpriseProviders(resolve));
  process.env.ENTERPRISE_OIDC_ISSUER='https://identity.example.test';process.env.ENTERPRISE_OIDC_CLIENT_ID='test';process.env.ENTERPRISE_OIDC_CLIENT_SECRET='fixture';
  process.env.ENTERPRISE_OIDC_GROUP_POLICY=JSON.stringify({issuer:'https://identity.example.test',version:'confirmed-1',confirmed_by:'NTT IAM',confirmed_at:'2026-10-08',groups:{readers:{application_roles:['viewer'],workspace_roles:['customer']}}});
  const claims={iss:'https://identity.example.test',sub:'alice',groups:['readers'],role:'admin',exp:Math.floor(Date.now()/1000)+1800};
  const [provider]=enterpriseProviders(resolve);
  await assert.rejects(()=>provider.profile({sub:'unknown',role:'admin'}));
  process.env.ENTERPRISE_OIDC_IDENTITIES=JSON.stringify({'https://identity.example.test|alice':{userId:'local-alice',orgId:'ntt'}});
  const user=await provider.profile({...claims,email:'alice@example.test'});assert.equal(user.id,'alice');assert.equal(user.provisionedUserId,'local-alice');assert.equal(user.role,'viewer');
  const [wrongOrg]=enterpriseProviders(async()=>({role:'admin',orgId:'other'}));await assert.rejects(()=>wrongOrg.profile(claims));
  const [missing]=enterpriseProviders(async()=>null);await assert.rejects(()=>missing.profile(claims));
 }finally{for(const k of keys){if(previous[k]===undefined)delete process.env[k];else process.env[k]=previous[k];}}
});

const issuer = 'https://identity.example.test';
const policy = {issuer, version: 'confirmed-1', confirmed_by: 'NTT IAM', confirmed_at: '2026-10-08', groups: {
  architects: {application_roles: ['editor'], workspace_roles: ['architect']},
}};
function configuration() {
  process.env.ENTERPRISE_OIDC_ISSUER = issuer;
  process.env.ENTERPRISE_OIDC_CLIENT_ID = 'test-client';
  process.env.ENTERPRISE_OIDC_CLIENT_SECRET = 'test-client-secret';
  process.env.ENTERPRISE_OIDC_IDENTITIES = JSON.stringify({[issuer+'|subject-1']: {userId: 'provisioned-user', orgId: 'ntt'}});
  process.env.ENTERPRISE_OIDC_GROUP_POLICY = JSON.stringify(policy);
}
const provisioned = {role: 'editor', orgId: 'ntt', orgName: 'NTT', mustChangePassword: false};
const claims = {iss: issuer, sub: 'subject-1', groups: ['architects'], role: 'admin', exp: Math.floor(Date.now()/1000)+1800};

test('OIDC profile preserves provisioned identity separately from Auth.js generated id', async () => {
  configuration();
  const [provider] = enterpriseProviders(async id => { assert.equal(id, 'provisioned-user'); return provisioned; });
  const result = await provider.profile(claims);
  assert.equal(result.id, 'subject-1');
  assert.equal(result.provisionedUserId, 'provisioned-user');
  assert.equal(result.role, 'editor');
  assert.deepEqual(result.enterpriseIdentity, {issuer, subject: 'subject-1', groups: ['architects'], policy_version: 'confirmed-1', expires_at: claims.exp});
});

test('OIDC cannot grant a role outside the confirmed group policy', async () => {
  configuration();
  const [provider] = enterpriseProviders(async () => ({...provisioned, role: 'admin'}));
  await assert.rejects(provider.profile(claims), /groups do not permit/);
});

test('OIDC rejects unknown subject, wrong issuer, missing groups and unconfirmed policy', async () => {
  configuration();
  const [provider] = enterpriseProviders(async () => provisioned);
  await assert.rejects(provider.profile({...claims, sub: 'unprovisioned'}), /not provisioned/);
  await assert.rejects(provider.profile({...claims, iss: 'https://wrong.example'}), /issuer or subject/);
  await assert.rejects(provider.profile({...claims, groups: undefined}), /group membership/);
  await assert.rejects(provider.profile({...claims, exp: 1}), /expired/);
  process.env.ENTERPRISE_OIDC_GROUP_POLICY = JSON.stringify({...policy, confirmed_by: ''});
  await assert.rejects(provider.profile(claims), /confirmed ownership/);
});

test('OIDC rejects organization mismatch and unavailable provisioned user', async () => {
  configuration();
  const [mismatch] = enterpriseProviders(async () => ({...provisioned, orgId: 'other'}));
  await assert.rejects(mismatch.profile(claims), /access is unavailable/);
  const [missing] = enterpriseProviders(async () => 'not_found');
  await assert.rejects(missing.profile(claims), /access is unavailable/);
});
