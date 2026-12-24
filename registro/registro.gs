// CHAPA TU AIRE: recibe los correos que la gente escribe en la pagina.
// Se pega en script.google.com con la cuenta del proyecto. Solo tiene permiso para enviar correos; no lee el buzon.
const PROYECTO = 'chapatuaire@gmail.com';
const MAXIMO_POR_DIA = 60;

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

// Ejecuta esta una vez para dar el permiso. No envia nada.
function permiso() {
  Logger.log('Listo. Correos disponibles hoy: ' + MailApp.getRemainingDailyQuota());
}
