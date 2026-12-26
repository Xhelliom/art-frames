import assert from 'node:assert/strict';
import {test} from 'node:test';
import fs from 'node:fs/promises';
import https from 'node:https';
import dns from 'node:dns/promises';
import {EventEmitter} from 'node:events';
import {newsSettings,timezoneOr} from '../src/server/settings.mjs';
import {feedUrl,newsFeeds} from '../src/server/topics.mjs';
import {buildNews,timeAgo,issue,newsPage} from '../src/server/page.mjs';
import {weatherView,conditions,fetchForecast} from '../src/server/weather.mjs';
import {sampleCache,sampleConfigFr,sampleForecast} from '../src/server/sample.mjs';

const manifest=JSON.parse(await fs.readFile(new URL('../layout.json',import.meta.url),'utf8'));
const setting=key=>manifest.settings.find(item=>item.key===key);
const zone='Europe/Paris';
const now=Date.parse('2026-12-04T07:15:00Z');
const item=(title,minutes)=>({title,source:'Le Quotidien',published_at:new Date(now-minutes*60000).toISOString()});
const feed=(label,values,extra={})=>({label,url:'https://news.google.com/rss?'+label,value:values,at:now-5*60000,error:null,loading:false,...extra});

test('without saved settings: French, France edition, celsius, Europe/Paris',()=>{
  assert.deepEqual([setting('language').type,setting('language').choices,setting('language').default],['choice',['Français','English'],'Français']);
  assert.equal(setting('region').default,'France (French)');
  assert.equal(setting('units').default,'celsius');
  const settings=newsSettings({});
  assert.deepEqual([settings.language,settings.region,settings.units],['Français','France (French)','celsius']);
  assert.equal(newsSettings({language:'Deutsch'}).language,'Français');
  assert.equal(newsSettings({language:'English'}).language,'English');
  assert.equal(newsSettings({units:'fahrenheit'}).units,'fahrenheit');
  assert.deepEqual(settings.feeds,[{url:'https://news.google.com/rss?hl=fr&gl=FR&ceid=FR%3Afr',label:'À la une'}]);
  assert.equal(feedUrl(),'https://news.google.com/rss?hl=fr&gl=FR&ceid=FR%3Afr');
  assert.equal(timezoneOr('nowhere/at-all'),'Europe/Paris');
});

test('section names follow the language; saved topic values stay the same',()=>{
  const topics=['Top stories','World','Nation','Business','Technology','Entertainment','Science','Sports','Health'].map(topic=>({topic}));
  assert.deepEqual(newsFeeds({topics:topics.slice(0,6)}).map(entry=>entry.label),['À la une','Monde','France','Économie','Technologie','Culture']);
  assert.deepEqual(newsFeeds({topics:topics.slice(6)}).map(entry=>entry.label),['Sciences','Sport','Santé']);
  assert.equal(newsFeeds({region:'United States (English)',topics:[{topic:'Nation'}]})[0].label,'États-Unis');
  assert.deepEqual(newsFeeds({language:'English',topics:topics.slice(0,3)}).map(entry=>entry.label),['Top stories','World','France']);
});

test('French durations and error messages',()=>{
  assert.equal(timeAgo(now-20000,now),'à l’instant');
  assert.equal(timeAgo(now-12*60000,now),'il y a 12 min');
  assert.equal(timeAgo(now-3*3600000,now),'il y a 3 h');
  assert.equal(timeAgo(now-30*3600000,now),'hier');
  assert.equal(timeAgo(now-80*3600000,now),'il y a 3 jours');
  assert.equal(issue('timeout'),'Google Actualités n’a pas répondu à temps.');
  assert.equal(issue('???'),'Le service d’actualités est indisponible.');
  assert.equal(issue('timeout','English'),'Google News did not respond in time.');
});

test('the French page model: date, headings, status and empty states',()=>{
  const options={now:new Date(now),timezone:zone};
  const news=buildNews({feeds:[feed('À la une',[item('Un titre',5)]),feed('Sport',null,{at:null,error:'timeout'})],weather:null},newsSettings({}),options);
  assert.deepEqual([news.day,news.date,news.heading],['vendredi','4 décembre','Les titres']);
  assert.equal(news.headlines[0].age,'il y a 5 min');
  assert.deepEqual(news.status,{title:'Sport : chargement impossible',detail:'Google Actualités n’a pas répondu à temps.'});
  assert.equal(buildNews({feeds:[],weather:null},newsSettings({}),{now:new Date('2026-11-01T12:00:00Z'),timezone:zone}).date,'1er novembre');
  const down=buildNews({feeds:[feed('À la une',null,{at:null,error:'network'})],weather:{value:null,at:null,error:'network',loading:false}},newsSettings({city:'Lyon'}),options);
  assert.equal(down.status.title,'Impossible de charger les titres');
  assert.equal(down.weather.message,'Météo indisponible.');
  const loading=buildNews({feeds:[],weather:{value:null,at:null,error:null,loading:true}},newsSettings({city:'Lyon'}),options);
  assert.equal(loading.weather.message,'Chargement des prévisions…');
  assert.equal(loading.empty,'Aucun titre récent.');
  const stale=buildNews({feeds:[feed('À la une',[item('Ancien',200)],{at:now-3*3600000,error:'network'})],weather:{value:sampleForecast(new Date(now),zone,'celsius'),at:now-2*3600000,error:'network',loading:false}},newsSettings({city:'Lyon'}),options);
  assert.equal(stale.updated,'Actualisé il y a 3 h');
  assert.deepEqual(stale.status,{title:'Titres enregistrés affichés',detail:'À la une : actualisation impossible. Google Actualités est injoignable.'});
  assert.equal(stale.weather.updated,'Prévisions actualisées il y a 2 h');
  const many=buildNews({feeds:['Monde','Sport','Santé'].map(label=>feed(label,null,{at:null,error:'timeout'})).concat(feed('Culture',[item('x',1)])),weather:null},newsSettings({}),options);
  assert.equal(many.status.title,'Monde, Sport +1 autre : chargement impossible');
});

test('French weather: celsius, 24-hour clock and conditions, with the same glyphs',()=>{
  const view=weatherView(sampleForecast(new Date(now),zone,'celsius'),{now:new Date(now),timezone:zone});
  assert.equal(view.unit,'C');
  assert.ok(view.high<30);
  assert.deepEqual(view.hours.map(hour=>hour.time),['9 h','12 h','15 h','18 h','21 h']);
  assert.deepEqual([view.hours[0].label,view.hours[0].icon],['Partiellement nuageux','Partly cloudy']);
  assert.deepEqual([null,0,2,3,45,61,71,80,95].map(code=>conditions(code)),['Conditions indisponibles','Ciel dégagé','Partiellement nuageux','Couvert','Brouillard','Pluie','Neige','Averses','Orages']);
  assert.equal(conditions(0,'English'),'Clear skies');
});

test('the French sample renders through the real cache path',async()=>{
  const snapshot={now:'2026-12-04T08:15:00+01:00',timezone:zone,art:{image:'/dayframe-art.jpg'}};
  const page=await newsPage(snapshot,sampleConfigFr,{cache:sampleCache(new Date(snapshot.now),zone,{config:sampleConfigFr}),waitMs:0});
  assert.equal(page.news.headlines.length,7);
  assert.equal(page.news.heading,'Les titres');
  assert.deepEqual([page.news.text.lang,page.news.text.outside,page.news.text.high,page.news.text.low],['fr','Dehors','Max','Min']);
  assert.equal(page.news.text.rain(70),'Pluie 70 %');
  assert.equal(page.news.weather.unit,'C');
});

// A fake Open-Meteo: results per geocoding language; records the forecast coordinates.
function openMeteo(t,{en=[],fr=[]}) {
  const seen={};
  t.mock.method(dns,'lookup',async()=>[{address:'8.8.8.8',family:4}]);
  t.mock.method(https,'get',(url,options,receive)=>{
    const geocoding=url.hostname.startsWith('geocoding');
    if (!geocoding) seen.latitude=Number(url.searchParams.get('latitude'));
    const body=geocoding ? {results:url.searchParams.get('language')==='fr' ? fr : en} : {};
    const request=new EventEmitter();
    queueMicrotask(()=>{const response=new EventEmitter();response.statusCode=200;response.headers={};response.complete=true;response.destroy=()=>{};receive(response);response.emit('data',Buffer.from(JSON.stringify(body)));response.emit('end');});
    return request;
  });
  return seen;
}
const place=(latitude,name,country_code,country,admin1,admin2)=>({latitude,longitude:1,name,country_code,country,admin1,admin2});
const find=async(t,city,results)=>{const seen=openMeteo(t,results);await fetchForecast({city,units:'celsius',timezone:zone});return seen.latitude;};

test('geocoding accepts a department and tells namesakes apart',async t=>{
  const en=[place(1,'Montreuil','FR','France','Île-de-France Region','Seine-Saint-Denis'),place(2,'Montreuil-sur-Mer','FR','France','Hauts-de-France','Pas-de-Calais'),place(3,'Montreuil','FR','France','Pays de la Loire Region','Vendée'),place(4,'Montreuil-le-Gast','FR','France','Brittany Region','Ille-et-Vilaine'),place(5,'Montreuil','FR','France','Brittany Region','Ille-et-Vilaine')];
  assert.equal(await find(t,'Montreuil, Vendée',{en}),3);
  t.mock.reset();
  assert.equal(await find(t,'montreuil, seine saint denis',{en}),1);
  t.mock.reset();
  assert.equal(await find(t,'Montreuil, Ille-et-Vilaine',{en}),5,'The exact name wins over a longer one');
  t.mock.reset();
  await assert.rejects(find(t,'Montreuil, Gironde',{en,fr:en}),/Provider unavailable/);
});

test('geocoding accepts French region and country names; existing forms still work',async t=>{
  const en=[place(10,'Londres','AR','Argentina','Catamarca')];
  const fr=[place(11,'Londres','GB','Royaume-Uni','Angleterre','Grand Londres'),place(10,'Londres','AR','Argentine','Catamarca')];
  assert.equal(await find(t,'Londres, Royaume-Uni',{en,fr}),11);
  t.mock.reset();
  assert.equal(await find(t,'Cambridge, États-Unis',{en:[place(12,'Cambridge','GB','United Kingdom','England'),place(13,'Cambridge','US','United States','Massachusetts')]}),13);
  t.mock.reset();
  assert.equal(await find(t,'Rouen, Normandie',{en:[place(14,'Rouen','FR','France','Normandy','Seine-Maritime')],fr:[place(14,'Rouen','FR','France','Normandie','Seine-Maritime')]}),14);
  t.mock.reset();
  assert.equal(await find(t,'Boston, MA',{en:[place(15,'Boston','GB','United Kingdom','England'),place(16,'Boston','US','United States','Massachusetts')]}),16);
  t.mock.reset();
  assert.equal(await find(t,'Milford, DE',{en:[place(17,'Milford','US','United States','Ohio','Delaware'),place(18,'Milford','US','United States','Delaware','Kent')]}),18,'The state wins over a county of the same name');
});
