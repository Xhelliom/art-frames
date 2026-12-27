// Every on-screen text, per `language` setting. The default matches layout.json.
export const defaultLanguage='Français';

const french={
  lang:'fr',locale:'fr-FR',title:'Actualités et météo',
  outside:'Dehors',high:'Max',low:'Min',rain:percent=>`Pluie ${percent} %`,
  // Keys are the topic choice values in layout.json; `Nation` is the edition's country.
  topics:{'Top stories':'À la une','World':'Monde','Business':'Économie','Technology':'Technologie','Entertainment':'Culture','Science':'Sciences','Sports':'Sport','Health':'Santé'},
  nations:{'U.S.':'États-Unis','U.K.':'Royaume-Uni','Australia':'Australie','Ireland':'Irlande','New Zealand':'Nouvelle-Zélande','India':'Inde','Germany':'Allemagne','Spain':'Espagne','Mexico':'Mexique','Italy':'Italie','Netherlands':'Pays-Bas','Brazil':'Brésil'},
  justNow:'à l’instant',minutesAgo:count=>`il y a ${count} min`,hoursAgo:count=>`il y a ${count} h`,yesterday:'hier',daysAgo:count=>`il y a ${count} jours`,
  hints:{
    'network':'Google Actualités est injoignable.',
    'timeout':'Google Actualités n’a pas répondu à temps.',
    'rate-limited':'Google Actualités limite les requêtes.',
    'invalid-feed':'Google Actualités a renvoyé un flux illisible.',
    'too-large':'Le flux dépasse la limite de téléchargement.',
    'access-denied':'Google Actualités a refusé la requête.',
    'not-found':'Google Actualités n’a pas de flux pour cette rubrique.',
    'redirect':'Google Actualités a déplacé ce flux.',
    'blocked-address':'L’adresse de Google Actualités est bloquée.',
  },
  unavailableService:'Le service d’actualités est indisponible.',
  more:count=>` +${count} ${count>1 ? 'autres' : 'autre'}`,
  allFailed:'Impossible de charger les titres',
  someFailed:names=>`${names} : chargement impossible`,
  showingLoaded:'Les autres rubriques sont affichées.',
  showingSaved:'Titres enregistrés affichés',
  refreshFailed:(names,reason)=>`${names} : actualisation impossible. ${reason}`,
  headlines:'Les titres',
  updated:ago=>`Actualisé ${ago}`,
  forecastUpdated:ago=>`Prévisions actualisées ${ago}`,
  forecastLoading:'Chargement des prévisions…',
  weatherUnavailable:'Météo indisponible.',
  unknownCity:'Ville introuvable. Essayez « Ville, département » ou un code postal.',
  noHeadlines:'Aucun titre récent.',
  conditions:{unknown:'Conditions indisponibles',clear:'Ciel dégagé',partly:'Partiellement nuageux',overcast:'Couvert',fog:'Brouillard',rain:'Pluie',snow:'Neige',showers:'Averses',storm:'Orages'},
  hour:hour=>`${hour} h`,
  date:(now,timeZone)=>now.toLocaleDateString('fr-FR',{month:'long',day:'numeric',timeZone}).replace(/^1 /,'1er '),
};

const english={
  lang:'en',locale:'en-US',title:'News & weather',
  outside:'Outside',high:'High',low:'Low',rain:percent=>`Rain ${percent}%`,
  topics:{},nations:{},
  justNow:'Just now',minutesAgo:count=>`${count} min ago`,hoursAgo:count=>`${count} hr ago`,yesterday:'Yesterday',daysAgo:count=>`${count} days ago`,
  hints:{
    'network':'Google News could not be reached.',
    'timeout':'Google News did not respond in time.',
    'rate-limited':'Google News is limiting requests.',
    'invalid-feed':'Google News returned an unreadable feed.',
    'too-large':'The feed is larger than the download limit.',
    'access-denied':'Google News refused the request.',
    'not-found':'Google News has no feed for this topic.',
    'redirect':'Google News moved this feed.',
    'blocked-address':'Google News resolved to a blocked address.',
  },
  unavailableService:'The news service is unavailable.',
  more:count=>` +${count} more`,
  allFailed:'Headlines couldn’t load',
  someFailed:names=>`${names} couldn’t load`,
  showingLoaded:'Showing the topics that loaded.',
  showingSaved:'Showing saved headlines',
  refreshFailed:(names,reason)=>`${names} couldn’t refresh. ${reason}`,
  headlines:'Headlines',
  updated:ago=>`Updated ${ago.toLowerCase()}`,
  forecastUpdated:ago=>`Forecast updated ${ago.toLowerCase()}`,
  forecastLoading:'Loading the forecast…',
  weatherUnavailable:'Weather is unavailable.',
  unknownCity:'Couldn’t find the city. Try “City, department” or a postal code.',
  noHeadlines:'No recent headlines.',
  conditions:{unknown:'Conditions unavailable',clear:'Clear skies',partly:'Partly cloudy',overcast:'Overcast',fog:'Foggy',rain:'Rain',snow:'Snow',showers:'Showers',storm:'Thunderstorms'},
  hour:hour=>`${hour%12 || 12} ${hour<12 ? 'AM' : 'PM'}`,
  date:(now,timeZone)=>now.toLocaleDateString('en-US',{month:'long',day:'numeric',timeZone}),
};

export const languages={'Français':french,'English':english};
export const languageOr=value=>Object.hasOwn(languages,value) ? value : defaultLanguage;
export const textsFor=value=>languages[languageOr(value)];
