import assert from 'node:assert/strict';
import {test} from 'node:test';
import fs from 'node:fs/promises';
import dns from 'node:dns/promises';
import https from 'node:https';
import {EventEmitter} from 'node:events';
import {fetchForecast} from '../src/server/weather.mjs';
import {buildNews} from '../src/server/page.mjs';
import {newsSettings} from '../src/server/settings.mjs';

// Open-Meteo geocoding answers recorded on 2026-12-05 and trimmed. No test uses the network.
const recorded=JSON.parse(await fs.readFile(new URL('./fixtures/geocoding.json',import.meta.url),'utf8'));
function openMeteo(t) {
  const seen={latitude:null};
  t.mock.method(dns,'lookup',async()=>[{address:'8.8.8.8',family:4}]);
  t.mock.method(https,'get',(url,options,receive)=>{
    let body={current:{temperature_2m:7}};
    if (url.hostname.startsWith('geocoding')) body={results:recorded[url.searchParams.get('name')]?.[url.searchParams.get('language')] || []};
    else seen.latitude=Number(url.searchParams.get('latitude'));
    const request=new EventEmitter();
    queueMicrotask(()=>{const response=new EventEmitter();response.statusCode=200;response.headers={};response.complete=true;response.destroy=()=>{};receive(response);response.emit('data',Buffer.from(JSON.stringify(body)));response.emit('end');});
    return request;
  });
  return seen;
}
const zone='Europe/Paris';
const find=async(t,city)=>{const seen=openMeteo(t);await fetchForecast({city,units:'celsius',timezone:zone});return seen.latitude;};

const paris=48.85341,annecy=45.90878,strasbourg=48.58392,boston=42.35843;
const found={
  // Postal codes, before or after the city, or alone.
  '75011 Paris':paris,'Paris 75011':paris,'Paris, 75011':paris,'75011':paris,'74000':annecy,
  // A code outside the named city's list of results: the city is searched in that department.
  'Annecy-le-Vieux 74000':45.91971,
  // Several precisions: the postal code picks among the four Saint-Savin, and every part is read.
  'Saint-Savin, 38300':45.62776,'Saint-Savin, 38300, france':45.62776,'Saint-Savin 33920, Gironde, France':45.13874,
  'Saint-Savin, Isère':45.62776,'Saint-Savin, France, Vienne':46.56605,'Saint-Savin, Vienne, France':46.56605,'38300, France':45.5864,
  // Department numbers and former regions.
  'Annecy, 74':annecy,'Strasbourg, Alsace':strasbourg,'Lyon, Rhône-Alpes':45.74906,
  // What already worked.
  'Paris':paris,'Lyon, FR':45.74906,'Nantes, Loire-Atlantique':47.21725,'Saint-Etienne':45.43389,"L'Haÿ-les-Roses":48.77935,
  'Lille, Hauts-de-France':50.63391,'Boston, MA':boston,'10001':40.71427,
};
for (const language of ['Français','English']) test(`French place forms and the usual ones find the right place (${language})`,async t=>{
  for (const [city,latitude] of Object.entries(found)) {
    t.mock.reset();
    assert.equal(await find(t,city,language),latitude,city);
  }
});

test('when the code search leaves the town out, the postal code picks it among the namesakes',async t=>{
  const all=recorded['38300'];
  t.after(()=>{recorded['38300']=all;});
  recorded['38300']={fr:[],en:[]};
  assert.equal(await find(t,'Saint-Savin, 38300, FR','Français'),45.62776);
});

test('a place that does not fit its precision stays unknown',async t=>{
  for (const city of ['Annecy, 75','Saint-Savin, Isère, Belgique','Saint-Savin, 38300, Gironde','Strasbourg, Bourgogne','Nulle part','Atlantide 99999']) {
    t.mock.reset();
    await assert.rejects(find(t,city,'Français'),{code:'unknown-city'},city);
  }
});

test('a place that cannot be found says what to try; other failures stay plain',()=>{
  const message=(language,error)=>buildNews({feeds:[],weather:{value:null,at:null,error,loading:false}},newsSettings({city:'Atlantide',language}),{now:new Date('2026-12-05T08:00:00Z'),timezone:zone}).weather.message;
  assert.match(message('Français','unknown-city'),/Essayez « Ville, département » ou un code postal/);
  assert.match(message('English','unknown-city'),/Try “City, department” or a postal code/);
  assert.equal(message('English','network'),'Weather is unavailable.');
});

test('the city setting shows a French example',async()=>{
  const layout=JSON.parse(await fs.readFile(new URL('../layout.json',import.meta.url),'utf8'));
  assert.match(layout.settings.find(setting=>setting.key==='city').description,/Annecy, 74/);
});
