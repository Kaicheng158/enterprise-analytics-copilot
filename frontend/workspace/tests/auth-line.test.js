import {test} from 'node:test';
import assert from 'node:assert/strict';
import {credentials} from '../auth-line.js';

const email='synthetic@example.com';
const secret='S'.repeat(12);

test('registration sends exactly the supported fields',()=>{
  const {body}=credentials(true,email,secret,'  Buyer  ',secret);
  assert.deepEqual(body,{account:email,password:secret,display_name:'Buyer'});
});
test('whitespace-only names and mismatches have no body',()=>{
  for (const args of [[' 　',secret],['Ana',''],['Ana',secret+' ']]) {
    assert.equal(credentials(true,email,secret,...args).body,undefined);
  }
});
test('login preserves password bytes and ignores stale registration fields',()=>{
  const value=' x ';
  assert.deepEqual(credentials(false,email,value,'Ana','stale').body,{account:email,password:value});
  assert.equal(credentials(false,email,'').body,undefined);
});
test('long fields report the correct reason without submitting',()=>{
  assert.equal(credentials(true,email,secret,'A'.repeat(81),secret).errors.name,'nameLength');
  assert.equal(credentials(false,email,secret.repeat(11)).errors.password,'maxLength');
  assert.equal(credentials(false,'z'.repeat(65)+email,secret).errors.email,'email');
});

test('bounds use code points and preserve international addresses',()=>{
  for (const n of [11,12,128,129]) {
    const value='💭'.repeat(n);
    assert.equal(!!credentials(true,'用户@例子.测试',value,'用户',value).body,n===12||n===128);
  }
  for (const bad of ['','a@b','x@y..z']) assert.equal(credentials(false,bad,secret).body,undefined);
});

test('only the practice login expands the reserved example domain',()=>{
  const short='synthetic@example';
  const login=(name,practice)=>credentials(false,name,secret,null,null,practice);
  assert.equal(login(short,true).body.account,email);
  assert.equal(login(' synthetic@EXAMPLE ',true).body.account.toLowerCase(),email);
  assert.equal(login(email,true).body.account,email);
  assert.equal(login(short,false).errors.email,'email');
  assert.equal(login('synthetic@other',true).errors.email,'email');
  assert.equal(credentials(true,short,secret,'Analyst',secret,true).errors.email,'email');
});
