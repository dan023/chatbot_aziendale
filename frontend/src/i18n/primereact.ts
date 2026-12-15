import { addLocale, locale } from "primereact/api";

// Testi interni dei componenti PrimeReact (calendario, paginatore, conferme…)
export function setupPrimeLocale() {
  addLocale("it", {
    firstDayOfWeek: 1,
    dayNames: ["domenica", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato"],
    dayNamesShort: ["dom", "lun", "mar", "mer", "gio", "ven", "sab"],
    dayNamesMin: ["D", "L", "M", "M", "G", "V", "S"],
    monthNames: [
      "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
      "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
    ],
    monthNamesShort: ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"],
    today: "Oggi",
    clear: "Cancella",
    accept: "Sì",
    reject: "No",
    choose: "Scegli",
    upload: "Carica",
    cancel: "Annulla",
    emptyMessage: "Nessun risultato",
    emptyFilterMessage: "Nessun risultato",
    dateFormat: "dd/mm/yy",
    weekHeader: "Sett",
    aria: {
      close: "Chiudi",
      prevPageLabel: "Pagina precedente",
      nextPageLabel: "Pagina successiva",
      firstPageLabel: "Prima pagina",
      lastPageLabel: "Ultima pagina",
      rowsPerPageLabel: "Righe per pagina",
      pageLabel: "Pagina {page}",
      selectAll: "Seleziona tutto",
      unselectAll: "Deseleziona tutto",
    },
  });
  locale("it");
}
