import {newsCache,newsRequest} from './cache.mjs';
import {newsSettings,displaySettings,timezoneOr,hostTimezone} from './settings.mjs';
import {weatherView} from './weather.mjs';
import {fitPage} from './view.mjs';
import {textsFor,defaultLanguage} from './i18n.mjs';

const maxAgeMs=72*3600000,staleMs=45*60000;

export function timeAgo(then,now,language=defaultLanguage) {
  const minutes=Math.floor((now-then)/60000),text=textsFor(language);
  if (!Number.isFinite(minutes)) return '';
  if (minutes<1) return text.justNow;
  if (minutes<60) return text.minutesAgo(minutes);
  const hours=Math.floor(minutes/60);
  if (hours<24) return text.hoursAgo(hours);
  const days=Math.floor(hours/24);
  return days===1 ? text.yesterday : text.daysAgo(days);
}

export function issue(code,language=defaultLanguage) {
  const text=textsFor(language);
  return Object.hasOwn(text.hints,code) ? text.hints[code] : text.unavailableService;
}
const summary=(feeds,text)=>feeds.slice(0,2).map(feed=>feed.label).join(', ')+(feeds.length>2 ? text.more(feeds.length-2) : '');
const key=title=>title.toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();

// One merged list: the top story of each topic in turn, then the next, without
// repeats. A topic label appears only when more than one topic is set.
export function mergeHeadlines(feeds,{count,now,language=defaultLanguage}) {
  const lists=feeds.map(feed=>(feed.value || []).filter(item=>{
    const published=Date.parse(item.published_at);
    return !Number.isFinite(published) || now-published<=maxAgeMs;
  }));
  const seen=new Set(),merged=[];
  for (let index=0;merged.length<count && lists.some(list=>index<list.length);index++) {
    lists.forEach((list,feedIndex)=>{
      const item=list[index];
      if (!item || merged.length>=count || seen.has(key(item.title))) return;
      seen.add(key(item.title));
      const published=Date.parse(item.published_at);
      merged.push({title:item.title,source:item.source,age:Number.isFinite(published) ? timeAgo(published,now,language) : '',topic:feeds.length>1 ? feeds[feedIndex].label : ''});
    });
  }
  return merged;
}

export function buildNews(read,settings,{now,timezone}) {
  const time=now.valueOf();
  const feeds=read.feeds;
  const {language}=settings,text=textsFor(language);
  const headlines=mergeHeadlines(feeds,{count:settings.count,now:time,language});
  const failed=feeds.filter(feed=>!feed.value && feed.error);
  const refreshFailed=feeds.filter(feed=>feed.value && feed.error);
  const saved=feeds.filter(feed=>feed.value && Number.isFinite(feed.at)).map(feed=>feed.at);
  const oldest=saved.length ? Math.min(...saved) : null;
  const allFailed=failed.length>0 && failed.length===feeds.length;
  const status=allFailed ? {title:text.allFailed,detail:issue(failed[0].error,language)}
    : failed.length ? {title:text.someFailed(summary(failed,text)),detail:failed.length===1 ? issue(failed[0].error,language) : text.showingLoaded}
    : refreshFailed.length ? {title:text.showingSaved,detail:text.refreshFailed(summary(refreshFailed,text),issue(refreshFailed[0].error,language))} : null;
  let weather=null;
  if (read.weather) {
    const view=read.weather.value ? weatherView(read.weather.value,{now,timezone,units:settings.units,language,fetchedAt:read.weather.at,location:settings.city}) : null;
    const ago=read.weather.at ? time-read.weather.at : 0;
    weather=view ? {...view,updated:ago>staleMs ? text.forecastUpdated(timeAgo(read.weather.at,time,language)) : ''}
      : {unavailable:true,location:settings.city,message:read.weather.error==='unknown-city' ? text.unknownCity : read.weather.loading && !read.weather.error ? text.forecastLoading : text.weatherUnavailable};
  }
  const day=now.toLocaleDateString(text.locale,{weekday:'long',timeZone:timezone});
  const date=text.date(now,timezone);
  const {lang,title,outside,high,low,rain}=text;
  return {
    day,date,weather,headlines,status,
    text:{lang,title,outside,high,low,rain},
    heading:feeds.length===1 ? feeds[0].label : text.headlines,
    updated:oldest!==null && time-oldest>staleMs ? text.updated(timeAgo(oldest,time,language)) : '',
    empty:headlines.length || allFailed ? '' : text.noHeadlines,
  };
}

// Keep the large base64 artwork out of the page model; the page links the host's copy.
function pageSnapshot(snapshot) {
  const {art,...rest}=snapshot;
  const {image_data,image_buffer,...artFields}=art && typeof art==='object' ? art : {};
  const encoded=typeof image_data==='string' ? image_data : null;
  if (encoded?.length>34_000_000) throw new Error('Artwork exceeds the display budget');
  if ((Buffer.isBuffer(image_buffer) ? image_buffer.length : encoded ? Buffer.byteLength(encoded,'base64') : 0)>25_000_000) throw new Error('Artwork exceeds the display budget');
  const result=structuredClone(rest);
  if (art && typeof art==='object') result.art=structuredClone(artFields);
  return result;
}

export function presentPage(snapshot,news) {
  const result=pageSnapshot(snapshot);
  const {show_art}=displaySettings(snapshot);
  // Host protocol name: keep 'dayframe' (see the host repo's names.py).
  const art=show_art && typeof result.art?.image==='string' && /^(?:\/(?!\/)|http:\/\/dayframe\.local\/)/.test(result.art.image) ? result.art : null;
  return {...result,show_art,news,art,layout:fitPage(news,result)};
}

// The production render: read the cache, then build the page model.
export async function newsPage(snapshot,config,{cache=newsCache,waitMs=3000}={}) {
  const parsed=new Date(snapshot.now);
  const now=Number.isFinite(parsed.valueOf()) ? parsed : new Date();
  const timezone=timezoneOr(snapshot.timezone);
  void hostTimezone.set(snapshot.timezone);
  const settings=newsSettings(config);
  const read=await cache.read(newsRequest(settings,timezone),{waitMs});
  if (read.preparing) return {preparing:true};
  return presentPage({...snapshot,timezone},buildNews(read,settings,{now,timezone}));
}
