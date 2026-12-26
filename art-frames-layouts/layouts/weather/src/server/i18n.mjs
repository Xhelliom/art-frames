// Every text the screen shows, in each choice of the `language` setting.
// French is the default, as in layout.json.
const shortWeekday=(date,locale)=>date.toLocaleDateString(locale,{weekday:'short',timeZone:'UTC'});
const capitalize=text=>text.charAt(0).toUpperCase()+text.slice(1);

const english={
  lang:'en',geocoding:'en',
  day:(now,timeZone)=>now.toLocaleDateString('en-US',{weekday:'long',timeZone}),
  date:(now,timeZone)=>now.toLocaleDateString('en-US',{month:'long',day:'numeric',timeZone}),
  weekday:date=>shortWeekday(date,'en-US'),
  // 12-hour clock in every unit, like morning and news; the layouts can share one TV.
  hour:hour=>`${hour%12 || 12} ${hour<12 ? 'AM' : 'PM'}`,
  clock:(hour,minutes)=>`${hour%12 || 12}:${minutes} ${hour<12 ? 'AM' : 'PM'}`,
  justNow:'Just now',
  minutesAgo:minutes=>`${minutes} min ago`,
  hoursAgo:hours=>`${hours} hr ago`,
  daysAgo:days=>days===1 ? 'Yesterday' : `${days} days ago`,
  hints:{
    'network':'Open-Meteo could not be reached.',
    'timeout':'Open-Meteo did not respond in time.',
    'rate-limited':'Open-Meteo is limiting requests.',
    'too-large':'The forecast is larger than the download limit.',
    'access-denied':'Open-Meteo refused the request.',
    'blocked-address':'Open-Meteo resolved to a blocked address.',
  },
  unavailable:'The weather service is unavailable.',
  noCity:{title:'No city set',detail:'Set your city in this layout’s settings to see the weather.'},
  failedTitle:'Weather is unavailable',
  unknownCity:city=>`Couldn’t find “${city}”. Try “City, department” or a postal code in this layout’s settings.`,
  outOfDate:'The saved forecast is out of date.',
  updated:ago=>`Updated ${ago.toLowerCase()}`,
  cityLost:'Couldn’t find the city. Try “City, department” or a postal code.',
  refreshFailed:hint=>'Couldn’t refresh. '+hint,
  conditions:{unknown:'Conditions unavailable',sunny:'Sunny',clear:'Clear',mostlyClear:'Mostly clear',partlyCloudy:'Partly cloudy',cloudy:'Cloudy',fog:'Fog',
    drizzle:'Drizzle',freezingDrizzle:'Freezing drizzle',lightRain:'Light rain',rain:'Rain',heavyRain:'Heavy rain',freezingRain:'Freezing rain',
    lightSnow:'Light snow',snow:'Snow',heavySnow:'Heavy snow',showers:'Showers',heavyShowers:'Heavy showers',snowShowers:'Snow showers',storms:'Thunderstorms',hail:'Storms with hail'},
  today:'Today',rainFact:'Rain',snowFact:'Snow',
  page:{title:'Weather',dateSeparator:', ',feels:value=>`Feels like ${value}°`,percent:value=>`${value}%`,
    high:'High',low:'Low',sunrise:'Sunrise',sunset:'Sunset',laterToday:'Later today',nextHours:'Next hours',week:'This week'},
};

const french={
  lang:'fr',geocoding:'fr',
  day:(now,timeZone)=>now.toLocaleDateString('fr-FR',{weekday:'long',timeZone}),
  date:(now,timeZone)=>now.toLocaleDateString('fr-FR',{month:'long',day:'numeric',timeZone}).replace(/^1 /,'1er '),
  weekday:date=>capitalize(shortWeekday(date,'fr-FR')),
  hour:hour=>`${hour} h`,
  clock:(hour,minutes)=>`${hour} h ${minutes}`,
  justNow:'à l’instant',
  minutesAgo:minutes=>`il y a ${minutes} min`,
  hoursAgo:hours=>`il y a ${hours} h`,
  daysAgo:days=>days===1 ? 'hier' : `il y a ${days} jours`,
  hints:{
    'network':'Open-Meteo est injoignable.',
    'timeout':'Open-Meteo n’a pas répondu à temps.',
    'rate-limited':'Open-Meteo limite les requêtes.',
    'too-large':'La prévision dépasse la taille de téléchargement autorisée.',
    'access-denied':'Open-Meteo a refusé la requête.',
    'blocked-address':'L’adresse d’Open-Meteo est bloquée.',
  },
  unavailable:'Le service météo est indisponible.',
  noCity:{title:'Aucune ville définie',detail:'Indiquez votre ville dans les réglages de cet écran pour afficher la météo.'},
  failedTitle:'Météo indisponible',
  unknownCity:city=>`Ville « ${city} » introuvable. Essayez « Ville, département » ou un code postal dans les réglages de cet écran.`,
  outOfDate:'La prévision enregistrée est périmée.',
  updated:ago=>`Mis à jour ${ago}`,
  cityLost:'Ville introuvable. Essayez « Ville, département » ou un code postal.',
  refreshFailed:hint=>'Actualisation impossible. '+hint,
  conditions:{unknown:'Conditions indisponibles',sunny:'Ensoleillé',clear:'Dégagé',mostlyClear:'Plutôt dégagé',partlyCloudy:'Partiellement nuageux',cloudy:'Nuageux',fog:'Brouillard',
    drizzle:'Bruine',freezingDrizzle:'Bruine verglaçante',lightRain:'Pluie faible',rain:'Pluie',heavyRain:'Forte pluie',freezingRain:'Pluie verglaçante',
    lightSnow:'Neige faible',snow:'Neige',heavySnow:'Forte neige',showers:'Averses',heavyShowers:'Fortes averses',snowShowers:'Averses de neige',storms:'Orages',hail:'Orages de grêle'},
  today:'Aujourd’hui',rainFact:'Pluie',snowFact:'Neige',
  page:{title:'Météo',dateSeparator:' ',feels:value=>`Ressenti ${value}°`,percent:value=>`${value}\u00a0%`,
    high:'Max.',low:'Min.',sunrise:'Lever',sunset:'Coucher',laterToday:'Plus tard aujourd’hui',nextHours:'Prochaines heures',week:'Cette semaine'},
};

export const defaultLanguage='Français';
export const languageOr=value=>value==='English' ? 'English' : defaultLanguage;
export const texts=language=>languageOr(language)==='English' ? english : french;
