const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../static/structure-limits-ui.js'), 'utf8');
const functions = source.slice(source.indexOf('  let licenseRequest'), source.indexOf('  window.loadStructureLimitsControls ='));
function setup(api) {
  const elements = {'sl-license-buy': {disabled:false}, 'sl-license-reason': {textContent:''}};
  let confirms=0,refreshes=0;
  const stored=new Map();
  const ctx=vm.createContext({api, state:{policy:{sale_available:true,price:2500,revision:'policy-1',actor_steam_id:'76561198000000001'}},
    sessionStorage:{setItem:(k,v)=>stored.set(k,v),removeItem:k=>stored.delete(k)},
    $:id=>elements[id], number:String, crypto:{randomUUID:()=> 'same-purchase-request-1'},
    window:{confirm:()=>{++confirms;return true;},loadStructureLimitsControls:async()=>{},loadStructureLimits:async force=>{assert.equal(force,true);++refreshes;}}});
  vm.runInContext(functions,ctx);
  return {ctx,elements,stored,confirms:()=>confirms,refreshes:()=>refreshes};
}
test('uncertain purchase retries the same key even while game confirmation is pending', async()=>{
  const bodies=[];
  const {ctx,elements,confirms,stored,refreshes}=setup(async(path,options)=>{
    bodies.push(JSON.parse(options.body));
    if(bodies.length===1)throw new Error('Conexão interrompida');
    return {ok:true,message:'Já registrada'};
  });
  await ctx.purchaseStructureLicense();
  assert.equal(stored.size,1);
  assert.equal(elements['sl-license-buy'].disabled,false);
  ctx.state.policy.sale_available=false;
  await ctx.purchaseStructureLicense();
  assert.equal(confirms(),1);
  assert.deepEqual(bodies[0],bodies[1]);
  assert.equal(stored.size,0);
  assert.equal(refreshes(),1);
  assert.equal(elements['sl-license-buy'].disabled,true);
});
test('double click cannot create parallel purchases',async()=>{
  let release,calls=0;
  const {ctx}=setup(()=>{++calls;return new Promise(resolve=>{release=resolve;});});
  const first=ctx.purchaseStructureLicense();
  await ctx.purchaseStructureLicense();
  assert.equal(calls,1);
  release({ok:true,message:'Registrada'});
  await first;
});
