'use strict';
const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {refresh,validate,render} = require('../examples/web/response/profile.cjs');
const defaults = require('../examples/web/response/responses.json');

test('reject ambiguous response keys, missing statuses and invalid business codes',async()=>{
  for (const change of [
    p=>p.fields.data=p.fields.message,
    p=>p.fields.code='code"',
    p=>delete p.errors[401],
    p=>p.errors[404].code=p.success.code,
    p=>p.success.code=2147483648,
    p=>p.errors[401].message='hello\nworld'
  ]) {
    const p=structuredClone(defaults);
    change(p);
    assert.throws(()=>validate(p),/responses.json/);
  }
  const p=structuredClone(defaults);
  p.success.message='@errors@';
  assert.match(await render(p),/@errors@/);
});

test('failed response package update restores previous package and lock',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'moraine-rollback-'));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const web=path.join(root,'vendor/web');
  await fs.mkdir(web,{recursive:true});
  for(const file of ['web.mor','moraine.json','.moraine-package.json','response.mor']){
    await fs.writeFile(path.join(web,file),'original');
  }
  await fs.writeFile(path.join(root,'responses.json'),JSON.stringify(defaults));
  await fs.writeFile(path.join(root,'moraine.lock'),'previous');
  await assert.rejects(refresh(root,async args=>{
    if(args[1]==='install') await fs.mkdir(web);
    if(args[1]==='lock'){
      await fs.writeFile(path.join(root,'moraine.lock'),'invalid');
      throw Error('lock failed');
    }
  }),/lock failed/);
  assert.equal(await fs.readFile(path.join(web,'response.mor'),'utf8'),'original');
  assert.equal(await fs.readFile(path.join(root,'moraine.lock'),'utf8'),'previous');
  assert.equal((await fs.readdir(root)).some(name=>name.startsWith('.responses-')),false);
});
