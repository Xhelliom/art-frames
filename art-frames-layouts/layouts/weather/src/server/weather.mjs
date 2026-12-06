import {ProviderError,cached,fetchText} from './fetch.mjs';
import {texts,languageOr} from './i18n.mjs';
import {formerRegion,isDepartment,inDepartment,fitting,readCity,readPostalCode,findByPostalCode} from './french-places.mjs';

// Open-Meteo adapter, adapted from the news layout. The background refresh
// fetches an eight-day forecast and the cache keeps it. Each render reads today
// and the week from it, so a saved forecast stays correct after midnight.
const states={AL:'Alabama',AK:'Alaska',AZ:'Arizona',AR:'Arkansas',CA:'California',CO:'Colorado',CT:'Connecticut',DE:'Delaware',FL:'Florida',GA:'Georgia',HI:'Hawaii',ID:'Idaho',IL:'Illinois',IN:'Indiana',IA:'Iowa',KS:'Kansas',KY:'Kentucky',LA:'Louisiana',ME:'Maine',MD:'Maryland',MA:'Massachusetts',MI:'Michigan',MN:'Minnesota',MS:'Mississippi',MO:'Missouri',MT:'Montana',NE:'Nebraska',NV:'Nevada',NH:'New Hampshire',NJ:'New Jersey',NM:'New Mexico',NY:'New York',NC:'North Carolina',ND:'North Dakota',OH:'Ohio',OK:'Oklahoma',OR:'Oregon',PA:'Pennsylvania',RI:'Rhode Island',SC:'South Carolina',SD:'South Dakota',TN:'Tennessee',TX:'Texas',UT:'Utah',VT:'Vermont',VA:'Virginia',WA:'Washington',WV:'West Virginia',WI:'Wisconsin',WY:'Wyoming',DC:'District of Columbia'};
// Common names for country codes.
const countries={USA:'US',UK:'GB'};

export const hosts={geocoding:'geocoding-api.open-meteo.com',forecast:'api.open-meteo.com'};
// Open-Meteo's hourly data starts at midnight of the first day. Keep four days,
// so a forecast saved late in the evening still fills the strip a day later.
export const forecastDays=8,maxHours=96;
// The language can change which place a city name means, so it is part of the key.
export const weatherKey=(city,units,timezone,language)=>JSON.stringify([city,units,timezone,languageOr(language)]);

// Compare place names without case, accents, hyphens or a leading French article.
const fold=value=>typeof value==='string' ? value.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[-’'\s]+/g,' ').trim().replace(/^(?:la|le|les|l) /,'') : null;
const frenchNames=new Intl.DisplayNames(['fr'],{type:'region'});
const frenchCountry=code=>/^[A-Z]{2}$/.test(code ?? '') ? frenchNames.of(code) : null;
// Regions and countries first, then departments and counties (admin2).
const levels=[item=>[item.admin1,item.admin1_code,item.country,item.country_code,frenchCountry(item.country_code)],item=>[item.admin2]];

// The places that fit one precision, best interpretation first.
function narrow(places,precision) {
  if (isDepartment(precision)) return places.filter(item=>inDepartment(item,precision));
  const code=precision.toUpperCase();
  // A 2-letter suffix can be a US state or a country code ("Toronto, CA").
  // Try the state or region name first, then the country code.
  for (const region of [states[code] || precision,formerRegion(precision),countries[code] || (code.length===2 ? code : null)].filter(Boolean).map(fold)) {
    for (const names of levels) {
      const matches=places.filter(item=>names(item).some(value=>fold(value)===region));
      if (matches.length) return matches;
    }
  }
  return [];
}
// The first place that fits every precision of “City, precision, precision”.
export const findPlace=(places,...precisions)=>fitting(places,precisions.filter(Boolean),narrow)[0];

async function locate(city,language) {
  return cached(`city:${languageOr(language)}:${city}`,3600,async()=>{
    const search=async(name,count,answer)=>{
      const params=new URLSearchParams({name,count,language:answer,format:'json'});
      const result=JSON.parse(await fetchText(`https://${hosts.geocoding}/v1/search?`+params,[hosts.geocoding],1_000_000,{timeoutMs:10000}));
      return result.results || [];
    };
    const postal=readPostalCode(city);
    let match;
    // A code is French, so its other precisions are matched against French names.
    if (postal) match=await findByPostalCode(postal,name=>search(name,'100','fr'),narrow);
    else {
      const {name,precisions}=readCity(city);
      // A precision is matched against English names first, which US state codes
      // expand to, then against French ones. A bare city name uses the setting.
      for (const answer of precisions.length ? ['en','fr'] : [texts(language).geocoding]) {
        match=findPlace(await search(name,precisions.length ? '100' : '10',answer),...precisions);
        if (match) break;
      }
    }
    if (!match || !Number.isFinite(match.latitude) || !Number.isFinite(match.longitude)) throw new ProviderError('unknown-city');
    return {latitude:match.latitude,longitude:match.longitude};
  },{failSeconds:300});
}

// Keep only the fields we show, with bounded arrays of numbers and times.
const numbers=(list,max)=>Array.isArray(list) ? list.slice(0,max).map(value=>typeof value==='number' && Number.isFinite(value) ? value : null) : [];
const times=(list,max)=>Array.isArray(list) ? list.slice(0,max).map(value=>typeof value==='string' && /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$/.test(value) ? value : null) : [];
export function pruneForecast(raw) {
  const current=raw?.current || {},daily=raw?.daily || {},hourly=raw?.hourly || {};
  const one=value=>typeof value==='number' && Number.isFinite(value) ? value : null;
  const days=forecastDays,hours=maxHours;
  return {
    current:{time:times([current.time],1)[0] ?? null,temperature_2m:one(current.temperature_2m),apparent_temperature:one(current.apparent_temperature),weather_code:one(current.weather_code),is_day:one(current.is_day)},
    daily:{time:times(daily.time,days),weather_code:numbers(daily.weather_code,days),temperature_2m_max:numbers(daily.temperature_2m_max,days),temperature_2m_min:numbers(daily.temperature_2m_min,days),
      precipitation_probability_max:numbers(daily.precipitation_probability_max,days),sunrise:times(daily.sunrise,days),sunset:times(daily.sunset,days)},
    hourly:{time:times(hourly.time,hours),temperature_2m:numbers(hourly.temperature_2m,hours),apparent_temperature:numbers(hourly.apparent_temperature,hours),weather_code:numbers(hourly.weather_code,hours),
      precipitation_probability:numbers(hourly.precipitation_probability,hours),is_day:numbers(hourly.is_day,hours)},
  };
}

export function forecastUrl({latitude,longitude},{units,timezone}) {
  const params=new URLSearchParams({latitude:String(latitude),longitude:String(longitude),timezone,temperature_unit:units,forecast_days:String(forecastDays),
    current:'temperature_2m,apparent_temperature,weather_code,is_day',
    daily:'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset',
    hourly:'temperature_2m,apparent_temperature,weather_code,precipitation_probability,is_day'});
  return `https://${hosts.forecast}/v1/forecast?`+params;
}

export async function fetchForecast({city,units,timezone,language}) {
  const location=await locate(city,language);
  return pruneForecast(JSON.parse(await fetchText(forecastUrl(location,{units,timezone}),[hosts.forecast],2_000_000,{timeoutMs:10000})));
}

// WMO weather codes as words and an icon name. Finer than morning and news,
// because here the weather is the whole screen.
export function conditions(code,{day=true,language}={}) {
  const words=texts(language).conditions;
  const is=(key,icon)=>({label:words[key],icon});
  const sky=(clear,night)=>day ? clear : night;
  if (code==null) return is('unknown','cloud');
  if (code===0) return is(sky('sunny','clear'),sky('sun','moon'));
  if (code===1) return is('mostlyClear',sky('sun','moon'));
  if (code===2) return is('partlyCloudy',sky('partly','partly-night'));
  if (code===3) return is('cloudy','cloud');
  if (code===45 || code===48) return is('fog','fog');
  if (code>=51 && code<=55) return is('drizzle','drizzle');
  if (code===56 || code===57) return is('freezingDrizzle','sleet');
  if (code===61) return is('lightRain','rain');
  if (code===63) return is('rain','rain');
  if (code===65) return is('heavyRain','rain');
  if (code===66 || code===67) return is('freezingRain','sleet');
  if (code===71) return is('lightSnow','snow');
  if (code===73 || code===77) return is('snow','snow');
  if (code===75) return is('heavySnow','snow');
  if (code===80) return is('showers','drizzle');
  if (code===81 || code===82) return is('heavyShowers','rain');
  if (code===85 || code===86) return is('snowShowers','snow');
  if (code===95) return is('storms','storm');
  if (code===96 || code===99) return is('hail','storm');
  return is('cloudy','cloud');
}

export function localClock(date,timezone) {
  const parts=new Intl.DateTimeFormat('en-US',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(date);
  const value=key=>parts.find(part=>part.type===key).value;
  return `${value('year')}-${value('month')}-${value('day')}T${value('hour')}:${value('minute')}`;
}
export const hourLabel=(time,language)=>texts(language).hour(Number(time.slice(11,13)));
export const clockLabel=(time,language)=>{
  if (typeof time!=='string' || time.length<16) return '';
  return texts(language).clock(Number(time.slice(11,13)),time.slice(14,16));
};
const round=value=>typeof value==='number' ? Math.round(value) : null;

// Points on the hourly strip, two hours apart. Eight points cover the rest of a
// morning; later in the day the strip runs on into tomorrow.
export const stripPoints=8,stripStep=2;

// The view of a saved forecast for one render: now, today, the strip and the week.
// fetchedAt decides whether "current" is still current; otherwise use this hour's forecast.
export function weatherView(raw,{now,timezone,units='fahrenheit',language,fetchedAt=now.valueOf()}) {
  const text=texts(language);
  const weekday=day=>text.weekday(new Date(day+'T12:00:00Z'));
  const clock=localClock(now,timezone),day=clock.slice(0,10);
  const daily=raw?.daily || {},hourly=raw?.hourly || {};
  const today=(daily.time || []).indexOf(day);
  const hours=hourly.time || [];
  const thisHour=hours.indexOf(clock.slice(0,13)+':00');
  if (today<0) return null;
  const fresh=now.valueOf()-fetchedAt<=90*60000;
  const current=raw?.current || {};
  let temperature=null,feels=null,code=null,isDay=null;
  if (fresh) {temperature=round(current.temperature_2m);feels=round(current.apparent_temperature);code=current.weather_code ?? null;isDay=current.is_day ?? null;}
  if (temperature==null && thisHour>=0) {
    temperature=round(hourly.temperature_2m?.[thisHour]);feels=round(hourly.apparent_temperature?.[thisHour]);
    code=hourly.weather_code?.[thisHour] ?? null;isDay=hourly.is_day?.[thisHour] ?? null;
  }
  const sunrise=daily.sunrise?.[today] ?? null,sunset=daily.sunset?.[today] ?? null;
  if (isDay==null && sunrise && sunset) isDay=clock>=sunrise && clock<sunset ? 1 : 0;
  const sky=conditions(code ?? daily.weather_code?.[today] ?? null,{day:isDay!==0,language});

  const strip=[];
  const first=hours.findIndex(time=>time && time>clock);
  for (let index=first;first>=0 && index<hours.length && strip.length<stripPoints;index+=stripStep) {
    const temp=round(hourly.temperature_2m?.[index]);
    if (temp==null || !hours[index]) continue;
    const {label,icon}=conditions(hourly.weather_code?.[index] ?? null,{day:hourly.is_day?.[index]!==0,language});
    const later=hours[index].slice(0,10)!==day;
    strip.push({time:hourLabel(hours[index],language),temperature:temp,label,icon,rain:round(hourly.precipitation_probability?.[index]),
      day:later && (!strip.length || !strip.at(-1).later) ? weekday(hours[index].slice(0,10)) : '',later});
  }

  const week=[];
  for (let index=today;index<(daily.time || []).length && week.length<7;index++) {
    const high=round(daily.temperature_2m_max?.[index]),low=round(daily.temperature_2m_min?.[index]);
    if (high==null || low==null || !daily.time[index]) continue;
    const {label,icon}=conditions(daily.weather_code?.[index] ?? null,{language});
    week.push({date:daily.time[index],today:index===today,name:index===today ? text.today : weekday(daily.time[index]),label,icon,high,low,rain:round(daily.precipitation_probability_max?.[index])});
  }

  return {
    unit:units==='celsius' ? 'C' : 'F',units,
    current:temperature,feels,label:sky.label,icon:sky.icon,
    high:round(daily.temperature_2m_max?.[today]),low:round(daily.temperature_2m_min?.[today]),
    rain:round(daily.precipitation_probability_max?.[today]),
    // Open-Meteo gives one chance for any precipitation; name the likely kind.
    rainLabel:conditions(daily.weather_code?.[today] ?? null).icon==='snow' ? text.snowFact : text.rainFact,
    sunrise:clockLabel(sunrise,language),sunset:clockLabel(sunset,language),
    hours:strip,week,
  };
}
