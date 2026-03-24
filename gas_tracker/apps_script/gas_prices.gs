/**
 * Spain Gas Price Tracker - Google Apps Script
 * =============================================
 * Fetches daily fuel prices from Spain's official Ministry of Industry API
 * (MINCOTUR - sedeaplicaciones.minetur.gob.es) for all 19 autonomous communities.
 *
 * HOW TO USE (one-time setup, ~2 minutes):
 *  1. Go to https://script.google.com  → New project
 *  2. Delete the empty function and paste ALL this code
 *  3. Click Run → initialSetup()
 *  4. Authorize the script when prompted (only once)
 *  5. Check the Execution log for your spreadsheet URL
 *  6. Done! Prices update automatically every day at 8:00 AM (Madrid time)
 */

// ── Constants ──────────────────────────────────────────────────────────────

const API_BASE = 'https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes';

const COMUNIDADES = [
  { id: '01', name: 'Andalucía' },
  { id: '02', name: 'Aragón' },
  { id: '03', name: 'Asturias' },
  { id: '04', name: 'Baleares' },
  { id: '05', name: 'Canarias' },
  { id: '06', name: 'Cantabria' },
  { id: '07', name: 'Castilla-La Mancha' },
  { id: '08', name: 'Castilla y León' },
  { id: '09', name: 'Cataluña' },
  { id: '10', name: 'Extremadura' },
  { id: '11', name: 'Galicia' },
  { id: '12', name: 'La Rioja' },
  { id: '13', name: 'Madrid' },
  { id: '14', name: 'Murcia' },
  { id: '15', name: 'Navarra' },
  { id: '16', name: 'País Vasco' },
  { id: '17', name: 'C. Valenciana' },
  { id: '18', name: 'Ceuta' },
  { id: '19', name: 'Melilla' },
];

const FUEL_FIELDS = {
  g95:       'Precio Gasolina 95 E5',
  g98:       'Precio Gasolina 98 E5',
  diesel:    'Precio Gasoleo A',
  dieselPlus:'Precio Gasoleo Premium',
  glp:       'Precio Gases licuados del petróleo',
};

const PROP_KEY = 'SPREADSHEET_ID';


// ── Entry Points ───────────────────────────────────────────────────────────

/**
 * Run this ONCE to create the spreadsheet and set up the daily trigger.
 */
function initialSetup() {
  const ss = getOrCreateSpreadsheet_();
  setupDailyTrigger_();
  updateGasPrices();
  Logger.log('\n══════════════════════════════════════════');
  Logger.log('  ✅  Setup complete!');
  Logger.log('  📊  Spreadsheet URL:');
  Logger.log('      ' + ss.getUrl());
  Logger.log('  ⏰  Auto-updates every day at 8:00 AM');
  Logger.log('══════════════════════════════════════════');
}

/**
 * Fetches today's gas prices and writes them to the spreadsheet.
 * Called automatically by the daily trigger.
 */
function updateGasPrices() {
  const ss = getOrCreateSpreadsheet_();
  const today = Utilities.formatDate(new Date(), 'Europe/Madrid', 'yyyy-MM-dd');
  Logger.log('Fetching gas prices for ' + today + ' ...');

  const rows = [];
  for (const ccaa of COMUNIDADES) {
    const stations = fetchStations_(ccaa.id);
    if (!stations || stations.length === 0) {
      Logger.log('  ⚠️  No data for ' + ccaa.name);
      continue;
    }
    const avg = calcAvg_(stations);
    rows.push([
      today,
      ccaa.name,
      avg.g95,
      avg.g98,
      avg.diesel,
      avg.dieselPlus,
      avg.glp,
      stations.length,
    ]);
    Logger.log('  ✓ ' + ccaa.name + ' (' + stations.length + ' stations)  G95=' + avg.g95);
    Utilities.sleep(300); // polite delay
  }

  if (rows.length === 0) {
    Logger.log('❌ No data fetched — API may be down. Retrying tomorrow.');
    return;
  }

  writeToDailySheet_(ss, rows, today);
  writeToHistoricalSheet_(ss, rows);
  updateDashboard_(ss, rows, today);

  Logger.log('✅ Done! ' + rows.length + ' regions updated → ' + ss.getUrl());
}


// ── API Helpers ────────────────────────────────────────────────────────────

function fetchStations_(comunidadId) {
  const url = API_BASE + '/EstacionesTerrestres/FiltroCCAA/' + comunidadId + '/';
  try {
    const resp = UrlFetchApp.fetch(url, { muteHttpExceptions: true });
    if (resp.getResponseCode() !== 200) return null;
    const data = JSON.parse(resp.getContentText());
    return data.ListaEESSPrecio || [];
  } catch (e) {
    Logger.log('Fetch error (' + comunidadId + '): ' + e);
    return null;
  }
}

function calcAvg_(stations) {
  const result = {};
  for (const [key, field] of Object.entries(FUEL_FIELDS)) {
    const prices = stations
      .map(s => parseFloat((s[field] || '').replace(',', '.')))
      .filter(p => !isNaN(p) && p > 0);
    result[key] = prices.length > 0
      ? (prices.reduce((a, b) => a + b, 0) / prices.length).toFixed(4)
      : null;
  }
  return result;
}


// ── Sheet Writers ──────────────────────────────────────────────────────────

function writeToDailySheet_(ss, rows, today) {
  let sheet = ss.getSheetByName('Resumen Diario');
  if (!sheet) {
    sheet = ss.insertSheet('Resumen Diario');
    const hdr = ['Fecha','Comunidad Autónoma','G95 (€/L)','G98 (€/L)',
                  'Diésel (€/L)','Diésel+ (€/L)','GLP (€/L)','N.º Estaciones'];
    setHeaderRow_(sheet, hdr, '#1a73e8');
  }

  // Remove stale rows for today before appending
  removeDateRows_(sheet, today);

  const startRow = sheet.getLastRow() + 1;
  sheet.getRange(startRow, 1, rows.length, rows[0].length).setValues(rows);
  applyPriceColors_(sheet, startRow, rows);
}

function writeToHistoricalSheet_(ss, rows) {
  let sheet = ss.getSheetByName('Histórico');
  if (!sheet) {
    sheet = ss.insertSheet('Histórico');
    const hdr = ['Fecha','Comunidad','G95','G98','Diésel','Diésel+','GLP','Estaciones'];
    setHeaderRow_(sheet, hdr, '#34a853');
  }
  const startRow = sheet.getLastRow() + 1;
  sheet.getRange(startRow, 1, rows.length, rows[0].length).setValues(rows);
}

function updateDashboard_(ss, rows, today) {
  let dash = ss.getSheetByName('Dashboard');
  if (!dash) {
    dash = ss.insertSheet('Dashboard', 0);
  }
  dash.clearContents().clearFormats();

  // Title
  dash.getRange('A1').setValue('🇪🇸  Precios de Combustible en España')
    .setFontSize(20).setFontWeight('bold').setFontColor('#1a73e8');
  dash.getRange('A2').setValue('Actualización automática diaria · Fuente: MINCOTUR (datos oficiales)')
    .setFontColor('#555555').setFontStyle('italic');
  dash.getRange('A3').setValue('Última actualización: ' + today)
    .setFontColor('#333333').setFontWeight('bold');

  // Headers
  const hdr = ['Comunidad Autónoma','G95 (€/L)','G98 (€/L)',
                'Diésel (€/L)','Diésel+ (€/L)','GLP (€/L)','N.º Estaciones'];
  setHeaderRow_(dash, hdr, '#1a73e8', 5);

  // Data
  const dataRows = rows.map(r => [r[1], r[2], r[3], r[4], r[5], r[6], r[7]]);
  if (dataRows.length > 0) {
    dash.getRange(6, 1, dataRows.length, 7).setValues(dataRows);
    applyPriceColors_(dash, 6, dataRows.map((r, i) => [rows[i][0], ...r]));
  }

  // National averages
  const avgRow = dash.getLastRow() + 2;
  dash.getRange(avgRow, 1).setValue('MEDIA NACIONAL')
    .setFontWeight('bold').setBackground('#f0f0f0');
  for (let col = 2; col <= 6; col++) {
    const colLetter = String.fromCharCode(64 + col);
    const formula = `=IFERROR(AVERAGE(${colLetter}6:${colLetter}${avgRow - 2}),"")`;
    dash.getRange(avgRow, col).setFormula(formula)
      .setFontWeight('bold').setBackground('#f0f0f0').setNumberFormat('0.0000');
  }

  dash.autoResizeColumns(1, 7);
  dash.setFrozenRows(5);
}


// ── Spreadsheet Utilities ──────────────────────────────────────────────────

function getOrCreateSpreadsheet_() {
  const props = PropertiesService.getScriptProperties();
  let id = props.getProperty(PROP_KEY);

  if (id) {
    try {
      return SpreadsheetApp.openById(id);
    } catch (_) {
      // If the sheet was deleted, create a new one
    }
  }

  const ss = SpreadsheetApp.create('Precios Gasolina España 🇪🇸 — Tracker Automático');
  // Delete the default empty sheet
  if (ss.getSheets().length > 0) {
    ss.deleteSheet(ss.getSheets()[0]);
  }
  props.setProperty(PROP_KEY, ss.getId());
  Logger.log('Created new spreadsheet: ' + ss.getUrl());
  return ss;
}

function setHeaderRow_(sheet, headers, color, row) {
  row = row || 1;
  const range = sheet.getRange(row, 1, 1, headers.length);
  range.setValues([headers])
    .setBackground(color)
    .setFontColor('white')
    .setFontWeight('bold');
  sheet.setFrozenRows(row);
}

function removeDateRows_(sheet, dateStr) {
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return;
  const dateVals = sheet.getRange(2, 1, lastRow - 1, 1).getValues();
  for (let i = dateVals.length - 1; i >= 0; i--) {
    if (dateVals[i][0] === dateStr) {
      sheet.deleteRow(i + 2);
    }
  }
}

// Color-code fuel price cells: green = cheap, yellow = mid, red = expensive
const PRICE_THRESHOLDS = {
  g95:    [1.55, 1.75],
  g98:    [1.70, 1.90],
  diesel: [1.45, 1.65],
};

function applyPriceColors_(sheet, startRow, rows) {
  // Columns 3-7 are fuel prices (index 2-6 in data)
  const fuelCols = [3, 4, 5, 6]; // G95, G98, Diesel, Diesel+
  const thresholds = [PRICE_THRESHOLDS.g95, PRICE_THRESHOLDS.g98,
                      PRICE_THRESHOLDS.diesel, PRICE_THRESHOLDS.diesel];

  for (let i = 0; i < rows.length; i++) {
    for (let j = 0; j < fuelCols.length; j++) {
      const col = fuelCols[j];
      const val = parseFloat(rows[i][col - 1]);
      if (isNaN(val) || val === 0) continue;
      const [low, high] = thresholds[j];
      let bg;
      if (val < low)       bg = '#c6efce'; // green
      else if (val < high) bg = '#ffeb9c'; // yellow
      else                 bg = '#ffc7ce'; // red
      sheet.getRange(startRow + i, col).setBackground(bg);
    }
  }
}


// ── Trigger Management ─────────────────────────────────────────────────────

function setupDailyTrigger_() {
  // Remove existing triggers for this function to avoid duplicates
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'updateGasPrices')
    .forEach(t => ScriptApp.deleteTrigger(t));

  ScriptApp.newTrigger('updateGasPrices')
    .timeBased()
    .everyDays(1)
    .atHour(8)
    .inTimezone('Europe/Madrid')
    .create();

  Logger.log('✅ Daily trigger set: every day at 08:00 Madrid time');
}
