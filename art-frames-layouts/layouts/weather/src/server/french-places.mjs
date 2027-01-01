// French ways to name a place that Open-Meteo does not search for itself:
// a postal code, a department number or a former region, alone or together.

// Department number to its `admin2` names, in Open-Meteo's French and English answers.
const departments={
  '01':['Ain'],'02':['Aisne'],'03':['Allier'],'04':['Alpes-de-Haute-Provence'],'05':['Hautes-Alpes'],'06':['Alpes-Maritimes'],'07':['Ardèche'],'08':['Ardennes'],'09':['Ariège'],
  10:['Aube'],11:['Aude'],12:['Aveyron'],13:['Bouches-du-Rhône'],14:['Calvados'],15:['Cantal'],16:['Charente'],17:['Charente-Maritime'],18:['Cher'],19:['Corrèze','Corrèze department'],
  '2A':['Corse-du-Sud','South Corsica'],'2B':['Haute-Corse','Upper Corsica'],
  21:['Côte-d’Or','Cote d’Or'],22:['Côtes-d’Armor'],23:['Creuse'],24:['Dordogne'],25:['Doubs'],26:['Drôme'],27:['Eure'],28:['Eure-et-Loir'],29:['Finistère'],
  30:['Gard'],31:['Haute-Garonne','Upper Garonne'],32:['Gers'],33:['Gironde'],34:['Hérault'],35:['Ille-et-Vilaine'],36:['Indre'],37:['Indre-et-Loire'],38:['Isère'],39:['Jura'],
  40:['Landes'],41:['Loir-et-Cher'],42:['Loire'],43:['Haute-Loire'],44:['Loire-Atlantique'],45:['Loiret'],46:['Lot'],47:['Lot-et-Garonne'],48:['Lozère'],49:['Maine-et-Loire'],
  50:['Manche'],51:['Marne'],52:['Haute-Marne'],53:['Mayenne','Mayenne department'],54:['Meurthe-et-Moselle'],55:['Meuse'],56:['Morbihan'],57:['Moselle'],58:['Nièvre'],59:['Nord','North'],
  60:['Oise'],61:['Orne'],62:['Pas-de-Calais'],63:['Puy-de-Dôme'],64:['Pyrénées-Atlantiques'],65:['Hautes-Pyrénées'],66:['Pyrénées-Orientales'],67:['Bas-Rhin'],68:['Haut-Rhin'],69:['Rhône'],
  70:['Haute-Saône'],71:['Saône-et-Loire'],72:['Sarthe'],73:['Savoie','Savoy'],74:['Haute-Savoie','Upper Savoy'],75:['Paris','Département de Paris','Paris Department'],76:['Seine-Maritime'],77:['Seine-et-Marne'],78:['Yvelines'],79:['Deux-Sèvres'],
  80:['Somme'],81:['Tarn'],82:['Tarn-et-Garonne'],83:['Var'],84:['Vaucluse'],85:['Vendée'],86:['Vienne'],87:['Haute-Vienne'],88:['Vosges'],89:['Yonne'],
  90:['Territoire de Belfort'],91:['Essonne'],92:['Hauts-de-Seine'],93:['Seine-Saint-Denis'],94:['Val-de-Marne'],95:['Val-d’Oise'],
};
// Overseas departments have a country code of their own.
const overseas={971:'GP',972:'MQ',973:'GF',974:'RE',976:'YT'};
// Country codes that use French postal codes.
const postalCountries=new Set(['FR','GP','MQ','GF','RE','YT','PM','BL','MF','MC']);

// Former regions to the current ones.
const regions={
  'Grand Est':['Alsace','Lorraine','Champagne-Ardenne'],
  'Nouvelle-Aquitaine':['Aquitaine','Limousin','Poitou-Charentes'],
  'Auvergne-Rhône-Alpes':['Auvergne','Rhône-Alpes'],
  'Bourgogne-Franche-Comté':['Bourgogne','Franche-Comté'],
  'Normandie':['Basse-Normandie','Haute-Normandie'],
  'Occitanie':['Languedoc-Roussillon','Midi-Pyrénées','Languedoc'],
  'Hauts-de-France':['Nord-Pas-de-Calais','Picardie'],
  'Centre-Val de Loire':['Centre'],
};

const fold=value=>typeof value==='string' ? value.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[-’'\s]+/g,' ').trim() : '';

export function formerRegion(precision) {
  const wanted=fold(precision);
  return Object.keys(regions).find(current=>regions[current].some(former=>fold(former)===wanted));
}

export const isDepartment=precision=>Object.hasOwn(departments,String(precision).toUpperCase()) || Object.hasOwn(overseas,String(precision));

export function inDepartment(place,number) {
  const code=String(number).toUpperCase();
  if (Object.hasOwn(overseas,code)) return place.country_code===overseas[code];
  return place.country_code==='FR' && Object.hasOwn(departments,code) && departments[code].some(name=>fold(name)===fold(place.admin2));
}

const isFrance=precision=>['france','fr'].includes(fold(precision));
const inFrance=place=>postalCountries.has(place.country_code) && place.country_code!=='MC';

// The places that fit every precision. “France” includes the overseas departments;
// `narrow` filters by any other one, in the screen's own way.
export const fitting=(places,precisions,narrow)=>precisions.reduce((list,precision)=>isFrance(precision) ? list.filter(inFrance) : narrow(list,precision),places);

const parts=value=>value.split(',').map(part=>part.trim()).filter(Boolean);

// “City, precision, precision…”
export function readCity(city) {
  const [name='',...precisions]=parts(city);
  return {name,precisions};
}

// “75011 Paris”, “Saint-Savin, 38300, France” or “75011”: the postal code, the city
// name if any, and the other precisions.
export function readPostalCode(city) {
  const match=/(?<![\p{L}\d])\d{5}(?![\p{L}\d])/u.exec(city);
  if (!match) return null;
  const rest=parts(city.slice(0,match.index)+city.slice(match.index+5));
  const name=rest.length && !isFrance(rest[0]) ? rest.shift() : '';
  return {code:match[0],name,precisions:rest};
}

const largest=places=>[...places].sort((a,b)=>(b.population || 0)-(a.population || 0))[0];

// `search` asks Open-Meteo for a name. It accepts a postal code alone, not a code with a city.
export async function findByPostalCode({code,name,precisions},search,narrow) {
  const keep=places=>fitting(places,precisions,narrow);
  const listed=places=>places.filter(place=>postalCountries.has(place.country_code) && place.postcodes?.includes(code));
  const named=places=>places.filter(place=>fold(place.name)===fold(name));
  const results=await search(code);
  const covered=keep(listed(results));
  // A code alone that is not French keeps the provider's first answer (a US ZIP code).
  if (!name) return largest(covered) || keep(results)[0];
  if (named(covered).length) return largest(named(covered));
  // Otherwise search the city: its postal codes choose among namesakes. Open-Meteo
  // does not list every code, so the code's department is the next best thing.
  const found=keep(await search(name));
  const numbers=code.startsWith('20') ? ['2A','2B'] : [code.slice(0,code.startsWith('97') ? 3 : 2)];
  for (const group of [listed(found),found.filter(place=>numbers.some(number=>inDepartment(place,number)))]) {
    if (group.length) return largest(named(group).length ? named(group) : group);
  }
  return largest(covered);
}
