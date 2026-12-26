import assert from 'node:assert/strict';
import test from 'node:test';

import {createAuthClient} from '../auth-client.js';

const response = (status, body) => ({
  ok: status >= 200 && status < 300,
  status,
  async json() { return body; }
});

test('missing or disabled auth service preserves Demo mode', async () => {
  const client = createAuthClient({fetchImpl:async () => response(404,{})});
  await client.bootstrap();
  assert.equal(client.snapshot.ready,true);
  assert.equal(client.enabled,false);
  assert.equal(client.session,null);
});

test('known enabled service failure stays fail-closed instead of falling back to Demo', async () => {
  let calls=0;
  const client=createAuthClient({fetchImpl:async () => {
    calls += 1;
    if(calls===1)return response(200,{enabled:true});
    throw new Error('network unavailable');
  }});
  await client.bootstrap();
  assert.equal(client.enabled,true);
  assert.equal(client.session,null);
  assert.equal(client.snapshot.errorKey,'errors.authUnavailable');
});

test('bootstrap resumes an authenticated session without storing credentials', async () => {
  const calls=[];
  const session={user:{display_name:'Synthetic Analyst'},csrf_token:'csrf-token'};
  const client=createAuthClient({fetchImpl:async (url,options={}) => {
    calls.push([url,options]);
    return url.endsWith('/config') ? response(200,{enabled:true}) : response(200,session);
  }});
  await client.bootstrap();
  assert.equal(client.enabled,true);
  assert.equal(client.session,session);
  assert.deepEqual(calls.map(([url])=>url),['/auth-api/config','/auth-api/session']);
});

test('register submits only the strict auth body and keeps the session in memory', async () => {
  const calls=[];
  const session={user:{display_name:'Synthetic Analyst'},csrf_token:'csrf-token'};
  const client=createAuthClient({fetchImpl:async (url,options={}) => {
    calls.push([url,options]);
    if(url.endsWith('/config'))return response(200,{enabled:true});
    if(url.endsWith('/session'))return response(401,{detail:{code:'auth_required'}});
    return response(201,session);
  }});
  await client.bootstrap();
  const accepted=await client.authenticate('register',{
    account:'analyst@example.com',display_name:'Synthetic Analyst',password:'synthetic-password-123'
  });
  assert.equal(accepted,true);
  assert.equal(client.session,session);
  const [url,options]=calls.at(-1);
  assert.equal(url,'/auth-api/register');
  assert.deepEqual(Object.keys(JSON.parse(options.body)).sort(),['account','display_name','password']);
});

test('logout sends the in-memory CSRF token and clears the session', async () => {
  const calls=[];
  const session={user:{display_name:'Synthetic Analyst'},csrf_token:'csrf-token'};
  const client=createAuthClient({fetchImpl:async (url,options={}) => {
    calls.push([url,options]);
    if(url.endsWith('/config'))return response(200,{enabled:true});
    if(url.endsWith('/session'))return response(200,session);
    return response(204,{});
  }});
  await client.bootstrap();
  assert.equal(await client.logout(),true);
  assert.equal(client.session,null);
  assert.equal(calls.at(-1)[1].headers['X-CSRF-Token'],'csrf-token');
});

test('safe server codes map to local UI keys without echoing response bodies', async () => {
  const client=createAuthClient({fetchImpl:async url =>
    url.endsWith('/config') ? response(200,{enabled:true}) :
    url.endsWith('/session') ? response(401,{detail:{code:'auth_required'}}) :
    response(401,{detail:{code:'auth_invalid_credentials',message:'PRIVATE'}})
  });
  await client.bootstrap();
  assert.equal(await client.authenticate('login',{account:'a@example.com',password:'wrong'}),false);
  assert.equal(client.snapshot.errorKey,'errors.authInvalid');
});

test('only a versioned local capability enables recovery',async()=>{
  for(const recovery of [undefined,'hold',true,'saved-code-v1']){
    const client=createAuthClient({fetchImpl:async url=>url.endsWith('/config')?
      response(200,{enabled:true,recovery}):response(401,{})});
    await client.bootstrap();
    assert.equal(client.recovery,recovery==='saved-code-v1');
  }
});

async function registrationClient(mode, replies) {
  const requests=[], changes=[];
  const client=createAuthClient({onChange:value=>changes.push(value),fetchImpl:async(url,options)=>{
    if (url==='/auth-api/config') return response(200,{enabled:true,email_verification:mode});
    if (url==='/auth-api/session') return response(401,{});
    requests.push({url,options});
    return replies.shift();
  }});
  await client.bootstrap();
  return {requests,changes,client};
}

test('signup codes use only the email and language, with a local-only synthetic inbox', async()=>{
  for (const mode of ['local','brevo']) {
    const id='a'.repeat(32);
    const {requests,client}=await registrationClient(mode,[response(200,{
      verification_id:id,preview_code:'001234',detail:'PRIVATE'
    })]);
    const account='new@example.com';
    const result=await client.registrationCode(account,'zh');
    assert.deepEqual(result, mode==='local'?{id,preview:'001234'}:{id});
    assert.equal(requests.length,1);
    const [{url,options}]=requests;
    assert.equal(url,'/auth-api/registration-code');
    assert.deepEqual(JSON.parse(options.body),{account,lang:'zh'});
    assert.equal(options.method,'POST');
    assert.equal(options.cache,'no-store');
    assert.equal(options.redirect,'error');
    assert.doesNotMatch(JSON.stringify(client.snapshot),/001234|a{32}|PRIVATE/);
  }
});

test('disabled verification and malformed code responses fail closed', async()=>{
  for (const mode of ['hold',undefined,true,'invalid']) {
    const {requests,client}=await registrationClient(mode,[]);
    assert.equal(client.verification,null);
    assert.equal((await client.registrationCode('new@example.com','en')).errorKey,'errors.codeUnavailable');
    assert.equal(requests.length,0);
  }
  const id='a'.repeat(32);
  for (const data of [null,{}, {verification_id:id}, {verification_id:id,preview_code:123456},
    {verification_id:id,preview_code:'00012x'}, {verification_id:'bad',preview_code:'000123'}, {preview_code:'000123'}]) {
    const {client}=await registrationClient('local',[response(200,data)]);
    assert.deepEqual(await client.registrationCode('new@example.com','en'),{errorKey:'errors.codeUnavailable'});
  }
});

test('verification failures stay inline and allow correction without storing a code or credentials', async()=>{
  const payload={account:'new@example.com',password:'synthetic-secret',display_name:'Test',
    verification_id:'b'.repeat(32),verification_code:'987654'};
  const session={user:{display_name:'Test'}};
  const {client,requests,changes}=await registrationClient('local',[
    response(422,{detail:{code:'auth_verification_invalid',message:'PRIVATE'}}),response(201,session)
  ]);
  assert.equal(await client.authenticate('register',payload),false);
  assert.equal(client.snapshot.errorKey,'errors.codeInvalid');
  assert.equal(client.snapshot.busy,false);
  assert.equal(changes.length,1);
  assert.equal(client.session,null);
  assert.deepEqual(JSON.parse(requests[0].options.body),payload);
  assert.doesNotMatch(JSON.stringify(client.snapshot),/987654|b{32}|synthetic-|PRIVATE/);
  assert.equal(await client.authenticate('register',{...payload,verification_code:'123456'}),true);
  assert.equal(client.session,session);
  assert.equal(changes.length,2);
  assert.equal((await client.registrationCode(payload.account,'en')).errorKey,'errors.codeUnavailable');
  assert.equal(requests.length,2);
});

test('delivery limits, owner restriction and unknown provider responses never trigger automatic resends', async()=>{
  for (const [status,code,key] of [[429,'auth_verification_limited','errors.codeLimited'],
    [403,'auth_verification_restricted','errors.codeRestricted'],[503,'auth_verification_unavailable','errors.codeUnavailable'],
    [500,'__proto__','errors.authUnknown']]) {
    const {requests,client}=await registrationClient('brevo',[response(status,{detail:{code,message:'PRIVATE'}})]);
    assert.deepEqual(await client.registrationCode('new@example.com','en'),{errorKey:key});
    assert.equal(requests.length,1);
  }
});
