import assert from 'node:assert/strict';
import {test} from 'node:test';
import fs from 'node:fs/promises';
import https from 'node:https';
import dns from 'node:dns/promises';
import {EventEmitter} from 'node:events';
import {experimental_AstroContainer} from 'astro/container';
import {dashboardView,weatherView,eventDuration,calendarIssue,clockTime} from '../src/lib/dashboard.ts';
import {dashboard} from '../src/server/dashboard.mjs';
import {weather,weatherData,createWeatherMemory} from '../src/server/weather.mjs';
import {calendarTimezone,calendarFeeds} from '../src/server/settings.mjs';

async function render(snapshot) {
 const chunks=new URL('../dist/server/chunks/',import.meta.url);
 for(const file of await fs.readdir(chunks)) {
  if(!file.startsWith('dashboard_')) continue;
  const module=await import(new URL(file,chunks));
  if(module.page) return (await experimental_AstroContainer.create()).renderToString(module.page().default,{locals:{snapshot}});
 }
 throw new Error('Built dashboard component missing; run the build first');
}
const raw={current:{temperature_2m:7,relative_humidity_2m:81,weather_code:1},daily:{temperature_2m_max:[9],temperature_2m_min:[3],sunset:['2026-12-04T16:55'],precipitation_probability_max:[60]},hourly:{time:['2026-12-04T15:00'],precipitation_probability:[60],rain:[.4],showers:[0]}};
const snapshot=(language,days,extra={})=>({language,now:`${days[0].date}T07:00:00Z`,timezone:'Europe/Paris',planner:{active:true,plan:{date:days[0].date,calendar_days:days,weather:weatherData(raw,days[0].date,'08:00','Lyon','celsius',language),...extra}}});
const friday=[{date:'2026-12-04',label:'Friday',events:[{time:'All day',all_day:true,title:'Marché de Noël',calendar:'Famille'},{time:'14:00 – 15:30',title:'Réunion',calendar:'Travail'}]}];

test('the manifest and the code default to French, Celsius and the same choices',async()=>{
 const manifest=JSON.parse(await fs.readFile(new URL('../layout.json',import.meta.url),'utf8'));
 const setting=key=>manifest.settings.find(item=>item.key===key);
 assert.deepEqual({type:setting('language').type,default:setting('language').default,choices:setting('language').choices},{type:'choice',default:'Français',choices:['Français','English']});
 assert.equal(setting('units').default,'celsius');
 assert.deepEqual(setting('units').choices,['fahrenheit','celsius']);
 const base={now:'2026-12-04T07:00:00Z',data:{}};
 const french=await dashboard(base,{calendars:[]});
 assert.equal(french.language,'Français');assert.equal(french.timezone,'Europe/Paris');
 assert.equal(french.planner.plan.calendar_days[0].label,'vendredi');
 const english=await dashboard(base,{calendars:[],language:'English'});
 assert.equal(english.language,'English');assert.equal(english.planner.plan.calendar_days[0].label,'Friday');
 assert.equal(calendarTimezone({}),'Europe/Paris');
 assert.deepEqual(calendarFeeds({work_calendar_url:'a',family_calendar_url:'b'}).map(feed=>feed.title),['Travail','Famille']);
 assert.deepEqual(calendarFeeds({language:'English',work_calendar_url:'a',family_calendar_url:'b'}).map(feed=>feed.title),['Work','Family']);
});

test('without a saved language the screen is entirely French with a 24-hour clock',async()=>{
 const html=await render(snapshot(undefined,friday));
 for(const text of [/<html lang="fr"/,/id="weekday"[^>]*>vendredi</,/id="date"[^>]*>4 décembre</,/>Journée</,/>14:00</,/aria-label="Durée : 1 h 30 min"/,/Extérieur/,/Partiellement nuageux/,/7°C/,/Maximale/,/Minimale/,/Humidité/,/Coucher du soleil/,/>16:55</,/Risque de pluie aujourd’hui/,/14:00 – 15:00/]) assert.match(html,text);
 assert.doesNotMatch(html,/\b(AM|PM)\b|Outside|Partly|Humidity|Sunset|All day|Friday|Dec 4|Duration/);
 assert.match(html,/id="weather-condition-glyph" d="M6 18h12/);
});

test('English keeps the previous display',async()=>{
 const html=await render(snapshot('English',friday));
 for(const text of [/<html lang="en"/,/id="weekday"[^>]*>Friday</,/id="date"[^>]*>Dec 4</,/>All day</,/>2:00 PM</,/aria-label="Duration: 1 hr 30 min"/,/Outside/,/Partly cloudy/,/Rain chance today/,/>4:55 PM</,/2:00 PM – 3:00 PM/]) assert.match(html,text);
});

test('French weekends, empty days, hidden events, tasks and the empty screen',async()=>{
 const weekend=[{date:'2026-10-31',label:'Saturday',events:[]},{date:'2026-11-01',label:'Sunday',events:[]}];
 const view=dashboardView(snapshot('Français',weekend));
 assert.equal(view.heading,'Week-end');assert.equal(view.date,'31 oct. – 1er nov.');
 assert.equal(dashboardView(snapshot('Français',[{date:'2026-12-05',events:[]},{date:'2026-12-06',events:[]}])).date,'5 – 6 décembre');
 assert.deepEqual(view.days.map(day=>[day.label,day.dateLabel]),[['samedi','31 oct.'],['dimanche','1er nov.']]);
 const english=dashboardView(snapshot('English',weekend));
 assert.equal(english.heading,'This weekend');assert.equal(english.date,'Oct 31 – Nov 1');
 assert.match(await render(snapshot('Français',weekend)),/Aucun agenda connecté\.|Aucun événement prévu\./);
 const busy=Array.from({length:40},(_,i)=>({time:`${String(6+Math.floor(i/3)).padStart(2,'0')}:${String(i%3*20).padStart(2,'0')} – 23:00`,title:'Réunion '+i}));
 const html=await render(snapshot('Français',[{date:'2026-12-04',events:busy}],{todos:['Une tâche','Deux','Trois','Quatre','Cinq','Six']}));
 assert.match(html,/class="more-events"[^>]*>[^<]*plus tard/);
 const light=await render(snapshot('Français',[{date:'2026-12-04',events:[]}],{todos:['a','b','c','d','e','f'],calendar_unavailable:true}));
 assert.match(light,/Les agendas sont indisponibles\./);assert.match(light,/Tâches/);assert.match(light,/\+1 autre tâche</);
 const empty=await render({now:'2026-12-04T07:00:00Z',planner:{active:false,plan:null}});
 assert.match(empty,/Votre collection,/);assert.match(empty,/connectez un agenda/);
});

test('French durations, sync states, conditions and rain timing',()=>{
 assert.equal(eventDuration({time:'09:00 – 09:30'}),'30 min');
 assert.equal(eventDuration({starts_at:'2026-12-04T08:00:00Z',ends_at:'2026-12-06T10:30:00Z'}),'2 j 2 h 30 min');
 assert.equal(clockTime('15:05'),'15:05');
 assert.equal(calendarIssue({issue:'network'}),'Le service d’agenda est injoignable.');
 assert.equal(calendarIssue({issue:'network'},'English'),'The calendar service could not be reached.');
 const sources=['Travail','Famille','Sport'].map(name=>({name,color:'#af2842',status:'unavailable'}));
 const view=dashboardView(snapshot('Français',friday,{calendars:sources}));
 assert.equal(view.status.title,'Travail, Famille +1 autre : synchronisation impossible');
 assert.equal(view.status.detail,'Les agendas disponibles sont affichés');
 assert.equal(weatherView(null).label,'Météo indisponible');
 assert.equal(weatherView(null,'English').label,'Weather unavailable');
 const rain=weatherView({rain_windows:[{start:'08:00',end:'10:00',ongoing:true}],stale:true});
 assert.equal(rain.rainTiming,'En ce moment – 10:00');assert.equal(rain.eyebrow,'Extérieur · Prévisions enregistrées');
 assert.equal(weatherView({rain_probability:40,rain_peak_time:'15:00'}).rainTiming,'Risque maximal vers 15:00');
 for(const [code,french,english] of [[0,'Ciel dégagé','Clear skies'],[3,'Couvert','Overcast'],[45,'Brouillard','Foggy'],[61,'Pluie','Rain'],[71,'Neige','Snow'],[80,'Averses','Showers'],[95,'Orages','Thunderstorms'],[undefined,'Conditions indisponibles','Conditions unavailable']]) {
  const data={current:{weather_code:code}};
  assert.equal(weatherData(data,'2026-12-04','08:00','x','celsius').label,french);
  assert.equal(weatherData(data,'2026-12-04','08:00','x','celsius','English').label,english);
  assert.equal(weatherView(weatherData(data,'2026-12-04','08:00','x','celsius')).glyphLabel,english);
 }
});

test('geocoding accepts departments and French country names without mixing up namesakes',async t=>{
 const places=[
  {latitude:1,longitude:1,admin1:'Occitanie',admin2:'Gers',country:'France',country_code:'FR'},
  {latitude:2,longitude:2,admin1:'Occitanie',admin2:'Hautes-Pyrénées',country:'France',country_code:'FR'},
  {latitude:3,longitude:3,admin1:'Massachusetts',country:'United States',country_code:'US'},
  {latitude:4,longitude:4,admin1:'England',country:'United Kingdom',country_code:'GB'},
 ];
 const french=[{latitude:5,longitude:5,admin1:'Bretagne',country:'France',country_code:'FR'}];
 let chosen,forecast;
 t.mock.method(dns,'lookup',async()=>[{address:'8.8.8.8',family:4}]);
 t.mock.method(https,'get',(url,options,receive)=>{
  const request=new EventEmitter();
  queueMicrotask(()=>{
   const response=new EventEmitter();response.statusCode=200;response.complete=true;receive(response);
   let body={current:{temperature_2m:7}};
   if(url.hostname.startsWith('geocoding')) body={results:url.searchParams.get('name')==='Brest' && url.searchParams.get('language')==='fr' ? french : places};
   else {chosen=url.searchParams.get('latitude');forecast=url.searchParams.get('temperature_unit');}
   response.emit('data',Buffer.from(JSON.stringify(body)));response.emit('end');
  });
  return request;
 });
 const memory=createWeatherMemory({load:async()=>null,save:async()=>{}});
 let day=0;
 const find=async(city,language)=>{chosen=null;const result=await weather({city,language},`2026-12-${String(++day).padStart(2,'0')}`,'08:00','Europe/Paris',{memory});assert.equal(result.unit,'C');assert.equal(forecast,'celsius');return chosen;};
 assert.equal(await find('Saint-Martin, Gers'),'1');
 assert.equal(await find('Saint-Martin, Hautes-Pyrénées'),'2');
 assert.equal(await find('Saint-Martin, hautes pyrenees','English'),'2');
 assert.equal(await find('Boston, MA'),'3');
 assert.equal(await find('Boston, États-Unis'),'3');
 assert.equal(await find('Londres, Royaume-Uni','English'),'4');
 assert.equal(await find('Brest, Bretagne'),'5');
 await assert.rejects(find('Saint-Martin, Finistère'));
});
