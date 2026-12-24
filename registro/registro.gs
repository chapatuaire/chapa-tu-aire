// CHAPA TU AIRE: recibe los correos que la gente escribe en la pagina y pide una revision cada 5 minutos.
// Se pega en script.google.com con la cuenta del proyecto. Envia correos y avisa a GitHub; no lee el buzon.
// La llave de GitHub va en Configuracion del proyecto > Propiedades del script, con el nombre GITHUB. Nunca aqui.
const PROYECTO = 'chapatuaire@gmail.com';
const MAXIMO_POR_DIA = 60;
const REVISION = 'https://api.github.com/repos/chapatuaire/chapa-tu-aire/actions/workflows/stock.yml/dispatches';

function doPost(e) {
  const p = (e && e.parameter) || {};
  const correo = String(p.correo || '').trim().toLowerCase();
  if (p.web) return responder('ok');                       // casilla trampa: solo la llenan los bots
  if (correo.length > 100 || !/^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$/.test(correo)) return responder('correo');
  const candado = LockService.getScriptLock();
  try {
    candado.waitLock(10000);
    const cache = CacheService.getScriptCache();
    if (cache.get(correo)) return responder('ok');         // doble toque
    const datos = PropertiesService.getScriptProperties();
    const hoy = Utilities.formatDate(new Date(), 'America/Lima', 'yyyy-MM-dd');
    const n = datos.getProperty('dia') === hoy ? Number(datos.getProperty('n')) : 0;
    if (n >= MAXIMO_POR_DIA) return responder('lleno');
    MailApp.sendEmail(PROYECTO, 'Registro web: ' + correo, 'No borres este correo: es parte de la lista de registrados.');
    datos.setProperties({ dia: hoy, n: String(n + 1) });
    cache.put(correo, '1', 600);
    return responder('ok');
  } catch (err) {
    return responder('error');
  } finally {
    candado.releaseLock();
  }
}

function doGet() {
  return ContentService.createTextOutput('CHAPA TU AIRE: registro activo');
}

function responder(estado) {
  return ContentService.createTextOutput(JSON.stringify({ estado: estado })).setMimeType(ContentService.MimeType.JSON);
}

// Ejecuta esta una vez: da los permisos y deja programada la revision cada 5 minutos.
function activar() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('revisar').timeBased().everyMinutes(5).create();
  Logger.log('Registro listo. Correos disponibles hoy: ' + MailApp.getRemainingDailyQuota());
  Logger.log(revisar());
}

// Le pide a GitHub una revision.
function revisar() {
  const llave = (PropertiesService.getScriptProperties().getProperty('GITHUB') || '').trim();
  if (!llave) return 'Falta la propiedad GITHUB: por ahora no se piden revisiones.';
  const r = UrlFetchApp.fetch(REVISION, {
    method: 'post', contentType: 'application/json', payload: JSON.stringify({ ref: 'main' }), muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + llave, Accept: 'application/vnd.github+json' }
  });
  const c = r.getResponseCode();
  if (c >= 200 && c < 300) return 'Revision pedida a GitHub. Todo listo.';
  if (c === 401 || c === 403 || c === 404) throw new Error('GitHub no acepta la llave (' + c + '). Revisa que sea del repositorio y tenga Actions: Read and write.');
  return 'GitHub respondio ' + c + '. Se reintenta en 5 minutos.';
}
