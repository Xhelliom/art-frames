import assert from 'node:assert/strict';
import {test} from 'node:test';
import fs from 'node:fs/promises';
import {buildWeather,timeAgo,issue,weatherPage} from '../src/server/page.mjs';
import {sampleCache,sampleConfig,sampleForecast} from '../src/server/sample.mjs';
import {weatherSettings,timezoneOr} from '../src/server/settings.mjs';
import {weatherView,conditions,clockLabel,hourLabel,findPlace,weatherKey} from '../src/server/weather.mjs';

const zone='Europe/Paris';
// Friday 4 December 2026, 8:15 in Paris.
const now=new Date('2026-12-04T07:15:00Z');
const settings=weatherSettings({city:'Lyon'});
const saved=(extra={})=>({weather:{value:sampleForecast(now,zone,{units:'celsius'}),at:now.valueOf()-6*60000,error:null,loading:false,...extra}});

test('with nothing saved the layout is French, in °C, on Paris time, as in the manifest',async()=>{
  const manifest=JSON.parse(await fs.readFile(new URL('../layout.json',import.meta.url),'utf8'));
  const language=manifest.settings.find(item=>item.key==='language');
  assert.equal(language.type,'choice');assert.equal(language.default,'Français');
  assert.deepEqual(language.choices,['Français','English']);
  assert.equal(manifest.settings.find(item=>item.key==='units').default,'celsius');
  assert.deepEqual(weatherSettings({}),{city:'',units:'celsius',language:'Français'});
  assert.equal(weatherSettings({language:'Deutsch'}).language,'Français');
  assert.equal(weatherSettings({language:'English'}).language,'English');
  assert.equal(weatherSettings({units:'fahrenheit'}).units,'fahrenheit');
  assert.equal(timezoneOr(undefined),'Europe/Paris');
});

test('the French day: date, 24-hour times, conditions and week names',()=>{
  const page=buildWeather(saved(),settings,{now,timezone:zone});
  assert.equal(`${page.day} ${page.date}`,'vendredi 4 décembre');
  const view=page.weather;
  assert.equal(view.unit,'C');assert.equal(view.label,'Plutôt dégagé');assert.equal(view.rainLabel,'Pluie');
  assert.equal(view.sunrise,'6 h 23');assert.equal(view.sunset,'16 h 34');
  assert.deepEqual(view.hours.slice(0,4).map(hour=>hour.time),['9 h','11 h','13 h','15 h']);
  assert.deepEqual(view.week.map(day=>day.name),['Aujourd’hui','Sam.','Dim.','Lun.','Mar.','Mer.','Jeu.']);
  assert.equal(view.week[0].today,true);
  assert.equal(typeof view.week[0].bar.now,'number');
  assert.equal(view.week[1].label,'Pluie');
  const first=buildWeather({weather:null},weatherSettings({}),{now:new Date('2026-12-01T12:00:00Z'),timezone:zone});
  assert.equal(first.date,'1er décembre');
});

test('French clock, strip day and conditions',()=>{
  assert.equal(hourLabel('2026-12-04T00:00'),'0 h');assert.equal(hourLabel('2026-12-04T23:00'),'23 h');
  assert.equal(clockLabel('2026-12-04T00:05'),'0 h 05');assert.equal(clockLabel(null),'');
  const evening=weatherView(sampleForecast(now,zone),{now:new Date('2026-12-04T19:40:00Z'),timezone:zone,fetchedAt:now.valueOf()});
  assert.deepEqual(evening.hours.map(hour=>hour.day).filter(Boolean),['Sam.']);
  assert.equal(conditions(0).label,'Ensoleillé');assert.equal(conditions(0,{day:false}).label,'Dégagé');
  assert.equal(conditions(null).label,'Conditions indisponibles');
  const codes=[null,0,1,2,3,45,51,56,61,63,65,66,71,73,75,80,81,85,95,96,100];
  for (const code of codes) {
    const french=conditions(code),english=conditions(code,{language:'English'});
    assert.notEqual(french.label,english.label,String(code));
    assert.equal(french.icon,english.icon);
  }
});

test('French durations, empty states and errors',()=>{
  assert.equal(timeAgo(now-20000,now),'à l’instant');
  assert.equal(timeAgo(now-12*60000,now),'il y a 12 min');
  assert.equal(timeAgo(now-3*3600000,now),'il y a 3 h');
  assert.equal(timeAgo(now-30*3600000,now),'hier');
  assert.equal(timeAgo(now-72*3600000,now),'il y a 3 jours');
  assert.equal(issue('network'),'Open-Meteo est injoignable.');
  assert.equal(issue('nope'),'Le service météo est indisponible.');
  for (const code of ['network','timeout','rate-limited','too-large','access-denied','blocked-address']) assert.notEqual(issue(code),issue(code,'English'),code);
  const stale=buildWeather(saved({at:now.valueOf()-2*3600000,error:'network'}),settings,{now,timezone:zone});
  assert.equal(stale.updated,'Mis à jour il y a 2 h · Actualisation impossible. Open-Meteo est injoignable.');
  const lostOld=buildWeather(saved({at:now.valueOf()-2*3600000,error:'unknown-city'}),settings,{now,timezone:zone});
  assert.equal(lostOld.updated,'Mis à jour il y a 2 h · Ville introuvable. Essayez « Ville, département » ou un code postal.');
  assert.deepEqual(buildWeather({weather:null},weatherSettings({}),{now,timezone:zone}).message,{title:'Aucune ville définie',detail:'Indiquez votre ville dans les réglages de cet écran pour afficher la météo.'});
  const lost=buildWeather({weather:{value:null,at:null,error:'unknown-city',loading:false}},weatherSettings({city:'Atlantide'}),{now,timezone:zone});
  assert.deepEqual(lost.message,{title:'Météo indisponible',detail:'Ville « Atlantide » introuvable. Essayez « Ville, département » ou un code postal dans les réglages de cet écran.'});
  const old=buildWeather({weather:{value:null,at:null,error:null}},settings,{now,timezone:zone});
  assert.equal(old.message.detail,'La prévision enregistrée est périmée.');
});

test('the default dev sample renders in French and °C; English stays available',async()=>{
  const snapshot={now:'2026-12-04T08:15:00+01:00',timezone:zone};
  const render=config=>weatherPage(snapshot,config,{cache:sampleCache(new Date(snapshot.now),zone,{config}),waitMs:0});
  const french=await render(sampleConfig);
  assert.equal(french.forecast.weather.unit,'C');assert.equal(french.forecast.weather.week[0].name,'Aujourd’hui');
  const english=await render({...sampleConfig,language:'English'});
  assert.equal(english.forecast.day,'Friday');assert.equal(english.forecast.weather.sunrise,'6:23 AM');
  assert.notEqual(weatherKey('Londres','celsius',zone,'Français'),weatherKey('Londres','celsius',zone,'English'));
});

// Trimmed from real Open-Meteo geocoding answers for “Saint-Denis” and “Boston”.
const place=(latitude,admin1,admin2,country,country_code)=>({latitude,longitude:1,admin1,admin2,country,country_code});
const saintDenis={
  fr:[place(-20.9,'Réunion','Réunion',undefined,'RE'),place(48.9,'Île-de-France','Seine-Saint-Denis','France','FR'),place(50.4,'Wallonie','Namur','Belgique','BE'),place(43.4,'Occitanie','Aude','France','FR')],
  en:[place(-20.9,'Reunion','La Reunion',undefined,'RE'),place(48.9,'Île-de-France Region','Seine-Saint-Denis','France','FR'),place(50.4,'Wallonia','Namur Province','Belgium','BE'),place(43.4,'Occitanie','Aude','France','FR')],
};

test('homonyms stay apart: region, department and French country names',()=>{
  for (const places of [saintDenis.fr,saintDenis.en,[...saintDenis.en,...saintDenis.fr]]) {
    assert.equal(findPlace(places,'La Réunion').latitude,-20.9);
    assert.equal(findPlace(places,'Seine-Saint-Denis').latitude,48.9);
    assert.equal(findPlace(places,'seine saint denis').latitude,48.9);
    assert.equal(findPlace(places,'Aude').latitude,43.4);
    assert.equal(findPlace(places,'Belgique').latitude,50.4);
    assert.equal(findPlace(places,'Nulle part'),undefined);
  }
  assert.equal(findPlace(saintDenis.fr,'').latitude,-20.9,'No precision takes the first place');
});

test('US states, country codes and common country names still work',()=>{
  const boston=[place(53,'England','Lincolnshire','United Kingdom','GB'),place(42.3,'Massachusetts','Suffolk','United States','US'),place(30.8,'Georgia','Thomas','United States','US')];
  const french=[place(42.3,'Massachusetts','Comté de Suffolk','États-Unis','US'),place(30.8,'Géorgie','Comté de Thomas','États-Unis','US')];
  const both=[...french,...boston];
  assert.equal(findPlace(both,'MA').latitude,42.3);
  assert.equal(findPlace(both,'GA').latitude,30.8,'The state wins over the country code');
  assert.equal(findPlace(both,'Géorgie').latitude,30.8);
  assert.equal(findPlace(both,'UK').latitude,53);
  assert.equal(findPlace(both,'Royaume-Uni').latitude,53);
  assert.equal(findPlace(both,'États-Unis').latitude,42.3);
});

// The lookup against a stand-in provider, in a process of its own.
test('two Saint-Denis give two places, and a French city name is searched in French',async(t)=>{
  const {execFile}=await import('node:child_process');
  const {promisify}=await import('node:util');
  const script=`
    import dns from 'node:dns/promises';import https from 'node:https';import {EventEmitter} from 'node:events';
    const answers=${JSON.stringify(saintDenis)};
    const london={fr:[{latitude:51.5,longitude:0,admin1:'Angleterre',country:'Royaume-Uni',country_code:'GB'}],en:[]};
    const asked=[],coordinates=[];
    dns.lookup=async()=>[{address:'8.8.8.8',family:4}];
    https.get=(url,options,done)=>{
      const request=new EventEmitter(),response=new EventEmitter();response.statusCode=200;response.headers={};
      let body={};
      if (url.hostname.startsWith('geocoding')) {const language=url.searchParams.get('language');asked.push(language);body={results:(url.searchParams.get('name')==='Londres'?london:answers)[language]};}
      else coordinates.push(url.searchParams.get('latitude'));
      queueMicrotask(()=>{done(response);response.emit('data',Buffer.from(JSON.stringify(body)));response.emit('end');});
      return request;
    };
    const {fetchForecast}=await import('./src/server/weather.mjs');
    const base={units:'celsius',timezone:'Europe/Paris'};
    await fetchForecast({...base,city:'Saint-Denis, La Réunion'});
    await fetchForecast({...base,city:'Saint-Denis, Seine-Saint-Denis'});
    await fetchForecast({...base,city:'Londres, Royaume-Uni',language:'English'});
    asked.length=0;await fetchForecast({...base,city:'Londres'});
    console.log(JSON.stringify({coordinates,asked}));
  `;
  const {stdout}=await promisify(execFile)(process.execPath,['--input-type=module','-e',script],{timeout:15000});
  assert.deepEqual(JSON.parse(stdout),{coordinates:['-20.9','48.9','51.5','51.5'],asked:['fr']});
});
