/* ======================================================================
   מערכת העיצוב האחת של מרכז הבדיקות — החלק שרץ בדפדפן (08.12.2026)

   כל דף:
     <link rel="stylesheet" href="lab-theme.css"><script src="lab-theme.js"></script>
     <body class="lab"> ...
     LabUI.applyLook();                                  // מחיל את המראה השמור
     LabUI.mountSettings(document.getElementById("x"));  // כפתור שפותח את חלונית ההגדרות
     LabUI.icon("chart")                                 // סמל בקו דק, כמחרוזת לתוך innerHTML
     LabUI.hydrateIcons()                                // מחליף כל <span data-ic="שם"> בסמל

   המראה נשמר במפתח אחד בדפדפן: "lab-look". בפעם הראשונה, אם אין עדיין מפתח כזה, נלקחת הבחירה
   הקיימת מדף ההשוואה בשמיעה ("listen-compare-view:look") — כך מה שהמשתמש כבר בחר עובר הלאה.
   המפתח הישן לא נמחק (דף השמיעה עדיין משתמש בו).
   ====================================================================== */
(function () {
  "use strict";
  const LOOK_KEY = "lab-look";
  const LEGACY_KEY = "listen-compare-view:look";
  const GOOGLE_FONTS = "https://fonts.googleapis.com/css2?family=Assistant:wght@400;600;700&family=Frank+Ruhl+Libre:wght@500;700" +
    "&family=Heebo:wght@400;600;700&family=Rubik:wght@400;600&family=Alef:wght@400;700&family=Noto+Serif+Hebrew:wght@500;700" +
    "&family=Noto+Sans+Hebrew:wght@400;600&family=David+Libre:wght@500;700&family=Varela+Round&family=IBM+Plex+Sans+Hebrew:wght@400;600&display=swap";

  /* ---------- סמלים: אותו אוסף כמו בדף ההשוואה בשמיעה, ועוד כמה לכלי הבדיקות ---------- */
  const ICONS = {
    play: '<path d="M8 5.5v13l10.5-6.5z"/>',
    pause: '<path d="M9 5.5v13M15 5.5v13"/>',
    stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2"/>',
    gauge: '<path d="M4.5 17a8 8 0 1 1 15 0"/><path d="M12 13.5l3.5-4"/><circle cx="12" cy="14" r="1" class="f"/>',
    volume: '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6"/><path d="M18.5 6.5a7.5 7.5 0 0 1 0 11"/>',
    wave: '<path d="M3 12h1.5M7 9v6M10.5 6v12M14 9v6M17.5 10.5v3M21 12h0"/>',
    theme: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 0 0 17z" class="f"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    checkc: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l3 3 5-6"/>',
    x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4.5M12 17.2v.1"/>',
    chart: '<path d="M4 20h16"/><path d="M7 16.5v-5M12 16.5V6M17 16.5v-8"/>',
    doc: '<path d="M7 3.5h7l4.5 4.5v12.5H7z"/><path d="M14 3.5V8h4.5"/><path d="M10 13h5.5M10 16.5h5.5"/>',
    undo: '<path d="M9 13.5L4.5 9 9 4.5"/><path d="M4.5 9H14a5.5 5.5 0 0 1 0 11h-3"/>',
    mark: '<path d="M7.5 4v6a4.5 4.5 0 0 0 9 0V4"/><path d="M5 20h14"/>',
    download: '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    next: '<path d="M14.5 6l-6 6 6 6"/>',
    prev: '<path d="M9.5 6l6 6-6 6"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M19.5 19.5l-4-4"/>',
    copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
    edit: '<path d="M4.5 19.5h4l10-10-4-4-10 10z"/><path d="M13 7l4 4"/>',
    note: '<path d="M5 4.5h14v11l-4 4H5z"/><path d="M15 19.5v-4h4"/><path d="M8.5 9h7M8.5 12.5h4"/>',
    layers: '<path d="M12 4l8.5 4.5L12 13 3.5 8.5z"/><path d="M3.5 12.5L12 17l8.5-4.5"/>',
    ban: '<circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/>',
    ear: '<path d="M7 9.5a5 5 0 0 1 10 0c0 3-3 3.5-3 6.5a2.5 2.5 0 0 1-5 0"/><path d="M10 10a2 2 0 0 1 4 0"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.1"/>',
    target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/>',
    // נוספו לכלי הבדיקות
    home: '<path d="M4 11l8-6.5 8 6.5"/><path d="M6.5 9.5V19.5h11V9.5"/><path d="M10 19.5v-5h4v5"/>',
    flask: '<path d="M9.5 3.5h5M10.5 3.5v6L5 19a1 1 0 0 0 .9 1.5h12.2a1 1 0 0 0 .9-1.5l-5.5-9.5v-6"/><path d="M7.5 14.5h9"/>',
    history: '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v3.5H8"/><path d="M12 8v4.5l3 2"/>',
    trophy: '<path d="M8 4.5h8v5a4 4 0 0 1-8 0z"/><path d="M8 6.5H5a3 3 0 0 0 3 4M16 6.5h3a3 3 0 0 1-3 4"/><path d="M12 13.5v3M8.5 20h7M10 16.5h4l.5 3.5h-5z"/>',
    shield: '<path d="M12 3.5l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9v-5z"/><path d="M9 12l2 2 4-4.5"/>',
    list: '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="5" cy="6.5" r="1" class="f"/><circle cx="5" cy="12" r="1" class="f"/><circle cx="5" cy="17.5" r="1" class="f"/>',
    text: '<path d="M5 6.5V5h14v1.5"/><path d="M12 5v14"/><path d="M9 19h6"/>',
    zoom: '<circle cx="11" cy="11" r="6"/><path d="M19.5 19.5l-4-4"/><path d="M8.5 11h5M11 8.5v5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    reset: '<path d="M5 12a7 7 0 1 0 2-4.9"/><path d="M5 4.5V8h3.5"/>',
    mic: '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5"/>',
    spark: '<path d="M12 4v4M12 16v4M4 12h4M16 12h4M6.5 6.5l2.5 2.5M15 15l2.5 2.5M17.5 6.5L15 9M9 15l-2.5 2.5"/>',
    // נוספו לדפי מרכז הבדיקות (שלבים 3–5)
    upload: '<path d="M12 20V9M7.5 13.5L12 9l4.5 4.5"/><path d="M5 4.5h14"/>',
    scale: '<path d="M12 4v16M7 20h10M5 7h14"/><path d="M5 7l-3 6a3 3 0 0 0 6 0zM19 7l-3 6a3 3 0 0 0 6 0z"/>',
    clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    book: '<path d="M4.5 5a2 2 0 0 1 2-2h13v16h-13a2 2 0 0 0-2 2z"/><path d="M4.5 19V5"/>',
    eye: '<path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.8"/>',
    dollar: '<path d="M12 3.5v17"/><path d="M16.5 7.5c0-1.7-2-3-4.5-3s-4.5 1.3-4.5 3 2 2.7 4.5 3.2 4.5 1.5 4.5 3.3-2 3-4.5 3-4.5-1.3-4.5-3"/>',
    // נוספו למעטפת עם סרגל הצד (09.12.2026)
    phone: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 17.5h2"/>',
    menu: '<path d="M4.5 7h15M4.5 12h15M4.5 17h15"/>',
    rail: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M14.5 4.5v15"/>',
    down: '<path d="M6 9.5l6 6 6-6"/>',
    external: '<path d="M13.5 4.5h6v6"/><path d="M19.5 4.5l-8 8"/><path d="M17.5 14v4.5a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18.5V8A1.5 1.5 0 0 1 6 6.5h4.5"/>',
    folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  };
  function icon(name, cls) {
    return `<svg class="i${cls ? " " + cls : ""}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name] || ""}</svg>`;
  }
  function hydrateIcons(root) {
    (root || document).querySelectorAll("[data-ic]").forEach(el => { el.outerHTML = icon(el.dataset.ic); });
  }

  /* ---------- ערכות הצבעים: [מפתח, שם, [רקע, כרטיס, מודגש, סמל, הדגשה, טבעת], עיקרית?] ---------- */
  const PALETTES = [
    ["paper", "שמנת בהיר", ["#f7f3ea", "#fffdf7", "#1f2a44", "#b08a2a", "#fbe7a6", "#1f2a44"], 1],
    ["white", "לבן בהיר", ["#f5f6f8", "#ffffff", "#1f2a44", "#b08a2a", "#fdf0b5", "#1f2a44"], 1],
    ["parchment", "קלף", ["#ece0c4", "#f7efdb", "#5a3a10", "#9a6f1c", "#efcf78", "#3a2a12"], 1],
    ["navy", "כחול כהה", ["#0d1526", "#142038", "#d4af5a", "#e2c16a", "#4a3f1c", "#c9a548"], 1],
    ["night", "לילה", ["#17150f", "#211e17", "#e0a63a", "#e6bf62", "#4a3d15", "#cfa852"], 1],
    ["ivory", "שנהב", ["#f8f5ee", "#fffefa", "#1f2a44", "#b08a2a", "#fae7a5", "#1f2a44"], 1],
    ["pearl", "פנינה", ["#f3f4f6", "#fcfcfd", "#1f2a44", "#b08a2a", "#fdeeb3", "#1f2a44"], 1],
    ["sand", "חול", ["#f4ecdf", "#fbf7f0", "#6b4a1e", "#b08a2a", "#f3d98a", "#1f2a44"], 1],
    ["stone", "אבן ירושלמית", ["#f1ece3", "#faf8f3", "#4a3f2c", "#b08a2a", "#f1db94", "#1f2a44"], 1],
    ["mint", "מנטה רכה", ["#eef6f2", "#fbfefc", "#1f5a4a", "#b08a2a", "#f6ecb0", "#1f2a44"], 1],
    ["sky", "תכלת", ["#eef5fb", "#fcfeff", "#1f4f7a", "#b08a2a", "#fdeeb0", "#1f2a44"], 1],
    ["lavender", "לבנדר", ["#f3f1f8", "#fdfcff", "#3d3466", "#b08a2a", "#fbeaa9", "#1f2a44"], 1],
    ["blush", "ורוד אבקה", ["#f9f1f1", "#fffbfb", "#6e2f45", "#b08a2a", "#fbe3a8", "#1f2a44"], 1],
    ["blue", "כחול רגוע", ["#eef3f8", "#fbfdff", "#2b6a8f", "#b08a2a", "#d8ecff", "#1f2a44"], 0],
    ["green", "ירוק רך", ["#eef3ec", "#fbfdf9", "#4b7a32", "#b08a2a", "#f2ecb0", "#1f2a44"], 0],
    ["contrast", "ניגודיות גבוהה", ["#ffffff", "#ffffff", "#0040c0", "#7a5600", "#ffe100", "#000000"], 0],
    ["site", "כמו באתר / במעבדה", ["#f3efe7", "#faf7f1", "#0f1d3f", "#b08a2a", "#f6e3a8", "#1f2a44"], 0],
    ["sitenight", "כמו באתר — לילה", ["#080d18", "#0d1526", "#2a5bc0", "#e2c16a", "#3a3216", "#c9a548"], 0],
  ];
  const DARK_PALETTES = ["night", "sitenight", "navy"];

  /* ---------- 47 הגופנים: [שם, שם בעברית, תיאור, קבוצה] ---------- */
  const FONTS = [
    ["Frank Ruhl Libre", "פרנק־ריהל", "קלאסי, כמו ספר — מומלץ לקריאה ארוכה", "web"],
    ["Noto Serif Hebrew", "נוטו סריף", "ספרותי ונקי", "web"],
    ["David Libre", "דוד ליברה", "מסורתי, מוכר מעיתונים", "web"],
    ["Assistant", "אסיסטנט", "נקי ומודרני", "web"],
    ["Heebo", "היבו", "מודרני וברור", "web"],
    ["Rubik", "רוביק", "עגלגל וידידותי", "web"],
    ["Alef", "אלף", "פשוט ומותאם למסך", "web"],
    ["Noto Sans Hebrew", "נוטו", "נייטרלי וקריא", "web"],
    ["IBM Plex Sans Hebrew", "פלקס", "טכני ומסודר", "web"],
    ["Varela Round", "וראלה", "רך ועגול", "web"],
    ["Narkisim", "נרקיסים", "קלאסי ישראלי, קריא מאוד", "local"],
    ["David", "דוד", "הגופן המוכר של מסמכים", "local"],
    ["FrankRuehl", "פרנק־ריהל של חלונות", "כמו ספר", "local"],
    ["Hadassah Friedlaender", "הדסה", "ספרותי, אלגנטי", "local"],
    ["Guttman Vilna", "גוטמן וילנא", "כמו בגמרא וילנא", "local"],
    ["Guttman Frank", "גוטמן פרנק", "ספר קודש", "local"],
    ["Guttman Haim", "גוטמן חיים", "ספרי, מעוגל", "local"],
    ["Guttman Mantova", "גוטמן מנטובה", "דפוס ישן", "local"],
    ["Guttman Hatzvi", "גוטמן הצבי", "בולט", "local"],
    ["Guttman Miryam", "גוטמן מרים", "נקי", "local"],
    ["Guttman Kav", "גוטמן קו", "דק ונקי", "local"],
    ["Guttman-Aram", "גוטמן ארם", "מודגש", "local"],
    ["Guttman Aharoni", "גוטמן אהרוני", "כבד, לכותרות", "local"],
    ["Guttman Drogolin", "גוטמן דרוגולין", "מעוצב", "local"],
    ["Guttman Mantova-Decor", "גוטמן מנטובה מקושט", "מקושט", "local"],
    ["Miriam", "מרים", "פשוט ונקי", "local"],
    ["Gisha", "גישה", "מודרני, נוח למסך", "local"],
    ["Rod", "רוד", "מודגש ועגלגל", "local"],
    ["Aharoni", "אהרוני", "כבד, לכותרות", "local"],
    ["Levenim MT", "לבנים", "מרובע", "local"],
    ["Segoe UI", "סגואי", "הגופן של חלונות", "local"],
    ["Arial", "אריאל", "נייטרלי", "local"],
    ["Tahoma", "טהומה", "צר וברור", "local"],
    ["Calibri", "קליברי", "רך", "local"],
    ["Times New Roman", "טיימס", "קלאסי", "local"],
    ["Lucida Sans Unicode", "לוסידה", "פשוט", "local"],
    ["Microsoft Sans Serif", "מיקרוסופט", "בסיסי", "local"],
    ["Arial Unicode MS", "אריאל מלא", "נייטרלי", "local"],
    ["Courier New", "קורייר", "מכונת כתיבה", "local"],
    ["Miriam Fixed", "מרים קבוע", "מכונת כתיבה", "local"],
    ["Guttman-CourMir", "גוטמן קורייר", "מכונת כתיבה", "local"],
    ["Guttman Myamfix", "גוטמן מרים קבוע", "מכונת כתיבה", "local"],
    ["Guttman Rashi", "כתב רש\"י", "כמו בפירוש רש\"י", "special"],
    ["Guttman Stam", "סת\"ם", "כתב ספר תורה", "special"],
    ["Guttman Stam1", "סת\"ם 2", "כתב ספר תורה", "special"],
    ["Guttman Yad", "כתב יד", "כתב יד", "special"],
    ["Guttman Yad-Brush", "כתב יד במכחול", "כתב יד", "special"],
  ];
  const FONT_GROUPS = [["web", "מהרשת"], ["local", "מותקנים אצלך במחשב"], ["special", "מיוחדים — קשים לקריאה ארוכה"]];
  const FONTS_UI = FONTS.filter(f => ["Assistant", "Heebo", "Rubik", "Alef", "Noto Sans Hebrew", "IBM Plex Sans Hebrew",
    "Segoe UI", "Gisha", "Arial", "Tahoma", "Miriam", "Rod", "Calibri"].includes(f[0]));
  const ZOOMS = [[0.9, "קטן"], [1, "רגיל"], [1.1, "גדול"], [1.25, "גדול מאוד"], [1.4, "ענק"]];
  const LINE_HEIGHTS = [[1.35, "צפוף"], [1.6, "רגיל"], [1.9, "מרווח"], [2.2, "מרווח מאוד"]];
  const SIZE_MIN = 14, SIZE_MAX = 34;

  /* ---------- המראה השמור ---------- */
  // אותם שדות כמו בדף ההשוואה בשמיעה, כדי שהמעבר יהיה שקוף
  const LOOK_DEFAULT = { text: "Frank Ruhl Libre", ui: "Assistant", size: 18, lh: 1.6, palette: "", zoom: 1, hl: "yellow", width: 860, skin: "ours" };
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } },
  };
  function loadLook() {
    let raw = store.get(LOOK_KEY), migrated = false;
    if (raw == null) {
      const legacy = store.get(LEGACY_KEY);
      if (legacy) { raw = legacy; migrated = true; }
    }
    let saved = {};
    try { saved = JSON.parse(raw || "{}") || {}; } catch (e) { saved = {}; }
    const look = { ...LOOK_DEFAULT, ...saved };
    if (!PALETTES.some(p => p[0] === look.palette)) look.palette = "";
    if (!FONTS.some(f => f[0] === look.text)) look.text = LOOK_DEFAULT.text;
    if (!FONTS.some(f => f[0] === look.ui)) look.ui = LOOK_DEFAULT.ui;
    look.size = Math.max(SIZE_MIN, Math.min(SIZE_MAX, +look.size || LOOK_DEFAULT.size));
    look.lh = +look.lh || LOOK_DEFAULT.lh;
    look.zoom = +look.zoom || 1;
    if (migrated) { look.migratedFrom = LEGACY_KEY; store.set(LOOK_KEY, JSON.stringify(look)); }
    return look;
  }
  let look = loadLook();
  const listeners = [];

  function resolvedPalette() {
    return look.palette || (matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "night" : "paper");
  }
  function ensureFontsLink() {
    if (document.getElementById("lab-google-fonts")) return;
    const pre = document.createElement("link"); pre.rel = "preconnect"; pre.href = "https://fonts.googleapis.com";
    const link = document.createElement("link"); link.rel = "stylesheet"; link.href = GOOGLE_FONTS; link.id = "lab-google-fonts";
    // לא חוסם את הדף בזמן שהגופנים יורדים מהרשת (בפעם הראשונה זה כמעט שנייה): נטען כ"הדפסה" ומופעל כשהגיע
    link.media = "print"; link.onload = () => { link.media = "all"; };
    document.head.append(pre, link);
  }
  function applyLook(patch) {
    if (patch) look = { ...look, ...patch };
    ensureFontsLink();
    const r = document.documentElement, st = r.style;
    st.setProperty("--optfont", `"${look.text}"`);
    st.setProperty("--uifont", `"${look.ui}"`);
    st.setProperty("--optsize", look.size + "px");
    st.setProperty("--lh", look.lh);
    if (document.body) document.body.style.zoom = look.zoom && look.zoom !== 1 ? look.zoom : "";   // גודל כל הדף
    const pal = resolvedPalette();
    r.dataset.theme = DARK_PALETTES.includes(pal) ? "dark" : "light";
    if (pal === "paper" || pal === "night") delete r.dataset.palette; else r.dataset.palette = pal;
    if (!r.getAttribute("dir")) r.setAttribute("dir", "rtl");
    store.set(LOOK_KEY, JSON.stringify(look));
    listeners.forEach(fn => { try { fn({ ...look }); } catch (e) { /* דף אחר — לא מפיל את ההגדרות */ } });
    return { ...look };
  }
  function setLook(patch) { applyLook(patch); if (popEl && !popEl.hidden) paint(); }
  function getLook() { return { ...look }; }
  function onChange(fn) { listeners.push(fn); }

  /* ---------- חלונית ההגדרות: ערכת צבעים, גופנים, גדלים ---------- */
  let popEl = null, anchorEl = null, popTab = "colors";
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function themeCard([k, n, c]) {
    const on = resolvedPalette() === k;
    return `<button type="button" class="lab-tcard" data-pal="${k}" aria-pressed="${on}"><span class="lab-tprev" style="background:${c[0]}">` +
      `<s style="background:${c[1]};border:2px solid ${c[5]}"></s><span style="flex:1;display:grid;gap:4px"><i style="background:${c[2]};width:70%"></i>` +
      `<i style="background:${c[4]};width:45%"></i></span><s style="background:${c[3]};width:10px;height:10px"></s></span>${esc(n)}</button>`;
  }
  function colorsTab() {
    const main = PALETTES.filter(p => p[3]);
    const ordered = [...main.filter(p => !DARK_PALETTES.includes(p[0])), ...main.filter(p => DARK_PALETTES.includes(p[0]))];
    const more = PALETTES.filter(p => !p[3]);
    const auto = !look.palette;
    return `<h4>ערכת צבעים — ${main.length} עיקריות</h4><div class="lab-themes">${ordered.map(themeCard).join("")}</div>
      <details ${more.some(p => p[0] === look.palette) ? "open" : ""}><summary>עוד ${more.length} ערכות</summary>
      <div class="lab-themes" style="margin-top:8px">${more.map(themeCard).join("")}</div></details>
      <div class="lab-chips" style="margin-top:12px"><button type="button" data-auto="1" aria-pressed="${auto}">לפי הגדרת המחשב (בהיר או כהה)</button></div>`;
  }
  function fontButtons(list, key) {
    return list.map(([f, n, d]) => `<button type="button" class="lab-fbtn" data-k="${key}" data-v="${esc(f)}" aria-pressed="${look[key] === f}"
      style="font-family:'${esc(f)}'"><span>${esc(n)}${key === "text" ? " — אמר רבא" : ""}</span><small>${esc(d)}</small></button>`).join("");
  }
  function fontsTab() {
    return `<h4>גופן הטקסט שקוראים (תמלולים, טקסט נכון) — ${FONTS.length} גופנים</h4>
      ${FONT_GROUPS.map(([g, title]) => `<div class="lab-muted" style="margin:10px 0 6px;font-size:13px">${title}</div>
        <div class="lab-fonts">${fontButtons(FONTS.filter(f => f[3] === g), "text")}</div>`).join("")}
      <h4>גופן הכפתורים והתפריטים</h4><div class="lab-fonts">${fontButtons(FONTS_UI, "ui")}</div>`;
  }
  function sizesTab() {
    const chips = (list, key) => list.map(([v, n]) => `<button type="button" data-k="${key}" data-v="${v}" aria-pressed="${+look[key] === v}">${n}</button>`).join("");
    return `<h4 id="lab-size-h">גודל הטקסט שקוראים</h4>
      <div class="lab-slide"><button type="button" class="lab-step" data-sz="-1" aria-label="קטן יותר">−</button>
      <input type="range" min="${SIZE_MIN}" max="${SIZE_MAX}" step="1" value="${look.size}" data-range="size" aria-labelledby="lab-size-h">
      <button type="button" class="lab-step" data-sz="1" aria-label="גדול יותר">+</button><b class="lab-ltr" data-out="size">${look.size}</b></div>
      <div class="lab-preview lab-read">אמר רבא: הלכה כרבי יהודה בזה ובזה. כך נראה הטקסט שקוראים.</div>
      <h4>גודל כל הדף (כפתורים, תפריטים וטקסט יחד)</h4><div class="lab-chips">${chips(ZOOMS, "zoom")}</div>
      <h4>מרווח בין שורות</h4><div class="lab-chips">${chips(LINE_HEIGHTS, "lh")}</div>`;
  }
  function paint() {
    if (!popEl) return;
    const tabs = [["colors", "צבעים", "theme"], ["fonts", "גופנים", "text"], ["sizes", "גדלים", "zoom"]];
    const body = popTab === "fonts" ? fontsTab() : popTab === "sizes" ? sizesTab() : colorsTab();
    const scroll = popEl.scrollTop;
    popEl.innerHTML = `<h2 id="lab-look-title">${icon("sliders")} הגדרות תצוגה</h2>
      <div class="lab-muted" style="font-size:13.5px">כל שינוי נראה מיד, ונשמר לכל הדפים של כלי הבדיקות.</div>
      <div class="lab-poptabs" role="tablist" aria-label="סוג ההגדרה">${tabs.map(([k, n, ic]) =>
        `<button type="button" class="lab-tab" role="tab" data-ptab="${k}" aria-selected="${popTab === k}" tabindex="${popTab === k ? 0 : -1}">${icon(ic)}${n}</button>`).join("")}</div>
      <div role="tabpanel" aria-label="${tabs.find(t => t[0] === popTab)[1]}">${body}</div>
      <div class="lab-popfoot"><button type="button" class="lab-pill sm" data-reset="1">${icon("reset")}חזרה לברירת המחדל</button>
      <button type="button" class="lab-pill sm primary" data-close="1">סגור</button></div>`;
    popEl.scrollTop = scroll;
  }
  function position() {
    if (!popEl || !anchorEl) return;
    const r = anchorEl.getBoundingClientRect(), w = popEl.offsetWidth, vw = document.documentElement.clientWidth;
    const z = parseFloat(document.body.style.zoom) || 1;     // כשכל הדף מוגדל, המיקום נמדד בפיקסלים מוגדלים
    let left = (r.left + r.width / 2) / z - w / 2;
    left = Math.max(8, Math.min(vw / z - w - 8, left));
    popEl.style.left = left + "px";
    // אין מקום מתחת לכפתור (למשל כפתור ההגדרות בתחתית סרגל הצד) — החלונית נפתחת מעליו
    const vh = document.documentElement.clientHeight, h = popEl.offsetHeight;
    const below = r.bottom / z + 8, above = r.top / z - 8 - h;
    popEl.style.top = (below + h > vh / z - 8 && above >= 8 ? above : Math.max(8, Math.min(below, vh / z - h - 8))) + "px";
  }
  function onPopClick(e) {
    const t = e.target.closest("button,input");
    if (!t) return;
    if (t.dataset.ptab) { popTab = t.dataset.ptab; popEl.scrollTop = 0; paint(); popEl.querySelector(`[data-ptab="${popTab}"]`).focus(); return; }
    if (t.dataset.pal) { setLook({ palette: t.dataset.pal }); return; }
    if (t.dataset.auto) { setLook({ palette: "" }); return; }
    if (t.dataset.k) { const k = t.dataset.k; setLook({ [k]: ["lh", "zoom"].includes(k) ? +t.dataset.v : t.dataset.v }); position(); return; }
    if (t.dataset.sz) { setLook({ size: Math.max(SIZE_MIN, Math.min(SIZE_MAX, look.size + +t.dataset.sz)) }); return; }
    if (t.dataset.reset) { look = { ...LOOK_DEFAULT }; applyLook(); paint(); position(); return; }
    if (t.dataset.close) closeSettings(true);
  }
  function onPopInput(e) {
    if (e.target.dataset.range === "size") {
      applyLook({ size: +e.target.value });
      const out = popEl.querySelector('[data-out="size"]'); if (out) out.textContent = look.size;
    }
  }
  function onPopKey(e) {
    const tab = e.target.closest("[data-ptab]");
    if (tab && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      const keys = ["colors", "fonts", "sizes"], i = keys.indexOf(tab.dataset.ptab);
      // מימין לשמאל: חץ שמאלה = הלשונית הבאה
      popTab = keys[(i + (e.key === "ArrowLeft" ? 1 : -1) + keys.length) % keys.length];
      paint(); popEl.querySelector(`[data-ptab="${popTab}"]`).focus(); e.preventDefault();
    }
  }
  function ensurePop() {
    if (popEl) return popEl;
    popEl = document.createElement("div");
    popEl.className = "lab-pop"; popEl.id = "lab-look-pop"; popEl.hidden = true;
    popEl.setAttribute("role", "dialog"); popEl.setAttribute("aria-labelledby", "lab-look-title");
    popEl.addEventListener("click", onPopClick);
    popEl.addEventListener("input", onPopInput);
    popEl.addEventListener("keydown", onPopKey);
    document.body.appendChild(popEl);
    document.addEventListener("mousedown", e => {
      if (!popEl.hidden && !popEl.contains(e.target) && !(anchorEl && anchorEl.contains(e.target))) closeSettings(false);
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !popEl.hidden) closeSettings(true); });
    window.addEventListener("resize", position);
    return popEl;
  }
  function openSettings(anchor, tab) {
    ensurePop();
    anchorEl = anchor || anchorEl;
    if (tab) popTab = tab;
    paint(); popEl.hidden = false; position();
    if (anchorEl) anchorEl.setAttribute("aria-expanded", "true");
    const first = popEl.querySelector(`[data-ptab="${popTab}"]`); if (first) first.focus();
  }
  function closeSettings(returnFocus) {
    if (!popEl) return;
    popEl.hidden = true;
    if (anchorEl) { anchorEl.setAttribute("aria-expanded", "false"); if (returnFocus) anchorEl.focus(); }
  }
  /** כפתור אחד שפותח וסוגר את חלונית ההגדרות. אם לא ניתן כפתור — נוצר כפתור סמל ומוחזר. */
  function mountSettings(button, opts) {
    opts = opts || {};
    if (!button) {
      button = document.createElement("button");
      button.type = "button"; button.className = "lab-ibtn";
      button.innerHTML = icon("sliders");
    }
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-controls", "lab-look-pop");
    if (!button.getAttribute("aria-label")) button.setAttribute("aria-label", "הגדרות תצוגה: צבעים, גופנים וגדלים");
    if (!button.title) button.title = "הגדרות תצוגה: צבעים, גופנים וגדלים";
    button.addEventListener("click", () => {
      ensurePop();
      if (!popEl.hidden && anchorEl === button) closeSettings(false); else openSettings(button, opts.tab);
    });
    return button;
  }

  /* ---------- עזרים קטנים לדפים ---------- */
  function badge(kind, text) {
    const map = { sure: ["sure", "checkc", "ודאי"], overlap: ["overlap", "warn", "בסיכון לחפיפה"], record: ["record", "trophy", "שיא"],
      below: ["below", "minus", "מתחת לשיא"], noise: ["noise", "wave", "בתוך הרעש"] };
    const [cls, ic, label] = map[kind] || ["kind", "info", kind];
    return `<span class="lab-badge ${cls}">${icon(ic)}${esc(text || label)}</span>`;
  }
  function progress(value, max, label) {
    const p = max ? Math.max(0, Math.min(100, 100 * value / max)) : 0;
    return `<div class="lab-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${max}" aria-valuenow="${value}"
      aria-label="${esc(label || "התקדמות")}"><span class="lab-track"><i style="width:${p.toFixed(1)}%"></i></span><b>${Math.round(p)}%</b></div>`;
  }
  function percent(x) { return (Math.round(x * 100) / 100).toFixed(2) + "%"; }

  window.LabUI = {
    LOOK_KEY, LEGACY_KEY, GOOGLE_FONTS, PALETTES, DARK_PALETTES, FONTS, FONT_GROUPS, FONTS_UI, ZOOMS, LINE_HEIGHTS, ICONS,
    LOOK_DEFAULT, icon, hydrateIcons, applyLook, setLook, getLook, onChange, loadLook, resolvedPalette,
    mountSettings, openSettings, closeSettings, badge, progress, percent, esc,
  };
  // המראה חל כמה שיותר מוקדם, כדי שלא יהבהב צבע אחר בזמן הטעינה
  applyLook();
  if (!document.body) document.addEventListener("DOMContentLoaded", () => applyLook());
})();
