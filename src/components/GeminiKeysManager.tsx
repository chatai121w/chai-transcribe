import { useEffect, useState } from "react";
import { Eye, EyeOff, ArrowUp, ArrowDown, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";
import { isGeminiFreeOnly, setGeminiFreeOnly } from "@/lib/personalGemini";
import {
  DEFAULT_PAID_CAP_USD,
  addGeminiKey,
  approveExtraGeminiSpend,
  getGeminiKeyStatus,
  getGeminiKeys,
  moveGeminiKey,
  pickGeminiKey,
  removeGeminiKey,
  updateGeminiKey,
  type GeminiKeyEntry,
  type GeminiKeyKind,
} from "@/lib/personalGemini";

/**
 * רשימת מפתחות גוגל (08.12.2026): חינמיים ובתשלום, לפי סדר השימוש.
 * האתר משתמש במפתח הראשון שלא נגמר ולא הגיע לתקרה, ועובר לבא אחריו לבד.
 * המפתחות נשמרים רק בדפדפן הזה (חוץ מהמפתח הראשי שלמעלה, שנשמר גם בענן).
 */
export function GeminiKeysManager({ mainKey, onChange }: { mainKey?: string; onChange?: () => void }) {
  const [freeOnly, setFreeOnly] = useState(isGeminiFreeOnly());
  const [keys, setKeys] = useState<GeminiKeyEntry[]>(() => getGeminiKeys());
  const [newKey, setNewKey] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [newKind, setNewKind] = useState<GeminiKeyKind>("paid");
  const [newCap, setNewCap] = useState(String(DEFAULT_PAID_CAP_USD));
  const [showNew, setShowNew] = useState(false);
  const [, setTick] = useState(0);

  useEffect(() => {
    const refresh = () => { setKeys(getGeminiKeys()); setTick((t) => t + 1); };
    window.addEventListener("personal-gemini-keys", refresh);
    window.addEventListener("personal-gemini-usage", refresh);
    const timer = window.setInterval(refresh, 30_000);
    return () => {
      window.removeEventListener("personal-gemini-keys", refresh);
      window.removeEventListener("personal-gemini-usage", refresh);
      window.clearInterval(timer);
    };
  }, []);

  const changed = () => { setKeys(getGeminiKeys()); setTick((t) => t + 1); onChange?.(); };
  const current = pickGeminiKey();

  const add = () => {
    const cap = Number(newCap);
    const added = addGeminiKey({
      key: newKey,
      label: newLabel,
      kind: newKind,
      monthlyCapUsd: newKind === "paid" ? (Number.isFinite(cap) && cap > 0 ? cap : DEFAULT_PAID_CAP_USD) : null,
    });
    if (!added) { toast.error(newKey.trim() ? "המפתח הזה כבר ברשימה" : "הדבק מפתח קודם"); return; }
    setNewKey(""); setNewLabel("");
    toast.success(`נוסף מפתח "${added.label}"`);
    changed();
  };

  return (
    <div className="space-y-3 rounded-md border border-border/60 bg-background p-3" dir="rtl">
      <div>
        <div className="text-sm font-medium">כל מפתחות גוגל, לפי סדר השימוש</div>
        <p className="text-xs text-muted-foreground">
          האתר משתמש במפתח הראשון שלא נגמר ולא הגיע לתקרה. כשמפתח נגמר (מכסה יומית, חסימה) או מגיע לתקרה החודשית,
          עוברים לבא אחריו בלי לעצור את העבודה. התקרה היא הערכה לפי המחירון, ונספרת רק לשימוש דרך האתר בדפדפן הזה.
        </p>
      </div>

      <label className="flex items-start gap-2 rounded-md border border-amber-300/70 bg-amber-50/60 p-2 text-sm dark:bg-amber-950/20" data-testid="gemini-free-only">
        <input type="checkbox" className="mt-1" checked={freeOnly}
          onChange={(e) => { setGeminiFreeOnly(e.target.checked); setFreeOnly(e.target.checked); changed(); }} />
        <span>
          <span className="font-medium">חינם בלבד</span>
          <span className="block text-xs text-muted-foreground">
            כשמסומן, מפתח בתשלום לא משמש בכלל — גם לא כשהחינמי נגמר. התמלול פשוט ייעצר עד שהמכסה החינמית תתחדש.
          </span>
        </span>
      </label>

      {keys.length === 0 && <p className="text-xs text-muted-foreground">עוד אין מפתחות.</p>}

      <ul className="space-y-2">
        {keys.map((entry, index) => {
          const status = getGeminiKeyStatus(entry);
          const isMain = !!mainKey && entry.key === mainKey.trim();
          const isCurrent = current?.id === entry.id;
          return (
            <li key={entry.id} className="rounded border border-border/60 p-2 space-y-1.5">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs tabular-nums text-muted-foreground">{index + 1}.</span>
                <Input
                  value={entry.label}
                  onChange={(e) => { updateGeminiKey(entry.id, { label: e.target.value }); changed(); }}
                  className="h-7 w-32 text-sm"
                  aria-label="שם המפתח"
                />
                <select
                  className="h-7 rounded border border-input bg-background px-1 text-sm"
                  value={entry.kind}
                  aria-label="סוג המפתח"
                  onChange={(e) => {
                    const kind = e.target.value as GeminiKeyKind;
                    updateGeminiKey(entry.id, { kind, monthlyCapUsd: kind === "paid" ? (entry.monthlyCapUsd ?? DEFAULT_PAID_CAP_USD) : null });
                    changed();
                  }}
                >
                  <option value="free">חינמי</option>
                  <option value="paid">בתשלום</option>
                </select>
                <span className="text-xs text-muted-foreground" dir="ltr">…{entry.key.slice(-4)}</span>
                {isMain && <span className="text-[11px] rounded bg-muted px-1.5">ראשי, נשמר בענן</span>}
                {isCurrent && <span className="text-[11px] rounded bg-green-600/15 text-green-700 px-1.5">בשימוש עכשיו</span>}
                {status.reason === "exhausted" && (
                  <span className="text-[11px] rounded bg-amber-500/15 text-amber-700 px-1.5">
                    נגמר עד {new Date(status.until || 0).toLocaleTimeString("he-IL", { hour: "2-digit", minute: "2-digit" })}
                  </span>
                )}
                {status.reason === "capped" && (
                  <span className="text-[11px] rounded bg-red-500/15 text-red-700 px-1.5">הגיע לתקרה — עצור</span>
                )}
                <div className="mr-auto flex items-center gap-0.5">
                  <Button type="button" variant="ghost" size="icon" className="h-7 w-7" disabled={index === 0}
                    aria-label="למעלה" onClick={() => { moveGeminiKey(entry.id, -1); changed(); }}>
                    <ArrowUp className="h-3.5 w-3.5" />
                  </Button>
                  <Button type="button" variant="ghost" size="icon" className="h-7 w-7" disabled={index === keys.length - 1}
                    aria-label="למטה" onClick={() => { moveGeminiKey(entry.id, 1); changed(); }}>
                    <ArrowDown className="h-3.5 w-3.5" />
                  </Button>
                  {!isMain && (
                    <Button type="button" variant="ghost" size="icon" className="h-7 w-7" aria-label="הסר מהרשימה"
                      onClick={() => { removeGeminiKey(entry.id); changed(); toast.success("המפתח הוסר מהדפדפן"); }}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>
              {entry.kind === "paid" && (
                <div className="flex items-center gap-2 flex-wrap text-xs">
                  <span>החודש: <b className="tabular-nums">{status.spentUsd.toFixed(2)}$</b> מתוך</span>
                  <Input
                    type="number" min={0} step={1}
                    value={entry.monthlyCapUsd ?? ""}
                    onChange={(e) => {
                      const v = Number(e.target.value);
                      updateGeminiKey(entry.id, { monthlyCapUsd: Number.isFinite(v) && v >= 0 ? v : DEFAULT_PAID_CAP_USD });
                      changed();
                    }}
                    className="h-7 w-20 text-xs"
                    aria-label="תקרה חודשית בדולרים"
                  />
                  <span>$ תקרה חודשית{status.capUsd != null && entry.monthlyCapUsd != null && status.capUsd > entry.monthlyCapUsd
                    ? ` (+${(status.capUsd - entry.monthlyCapUsd).toFixed(0)}$ שאושרו החודש)` : ""}</span>
                  {status.reason === "capped" && (
                    <Button type="button" size="sm" variant="outline" className="h-7 text-xs"
                      onClick={() => { approveExtraGeminiSpend(entry.id, 5); changed(); toast.success("אושרו עוד 5$ לחודש הזה"); }}>
                      אשר עוד 5$ החודש
                    </Button>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <div className="space-y-2 border-t border-border/60 pt-3">
        <Label htmlFor="gemini-new-key">הוספת מפתח</Label>
        <div className="relative">
          <Input
            id="gemini-new-key"
            type={showNew ? "text" : "password"}
            placeholder="הדבק כאן מפתח גוגל"
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            dir="ltr"
            className="pr-10"
            autoComplete="off"
          />
          <Button type="button" variant="ghost" size="sm" className="absolute left-0 top-0 h-full px-3 hover:bg-transparent"
            onClick={() => setShowNew(!showNew)} aria-label={showNew ? "הסתר" : "הצג"}>
            {showNew ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </Button>
        </div>
        <div className="flex items-center gap-2 flex-wrap text-sm">
          <Input value={newLabel} onChange={(e) => setNewLabel(e.target.value)} placeholder="שם (לא חובה)" className="h-8 w-36" />
          <select className="h-8 rounded border border-input bg-background px-1" value={newKind}
            onChange={(e) => setNewKind(e.target.value as GeminiKeyKind)} aria-label="סוג המפתח החדש">
            <option value="paid">בתשלום</option>
            <option value="free">חינמי</option>
          </select>
          {newKind === "paid" && (
            <span className="inline-flex items-center gap-1">
              תקרה חודשית
              <Input type="number" min={0} step={1} value={newCap} onChange={(e) => setNewCap(e.target.value)} className="h-8 w-20" />
              $
            </span>
          )}
          <Button type="button" size="sm" variant="secondary" onClick={add}>הוסף</Button>
        </div>
        <p className="text-xs text-muted-foreground">
          מפתח בתשלום: גוגל לא משתמשת בהקלטות לשיפור המוצרים שלה, ונפתחים המנועים החזקים (פרו, גמיני 4).
          לפי תנאי גוגל אסור לפתוח חשבונות נוספים רק כדי להכפיל את המכסה החינמית.
        </p>
      </div>
    </div>
  );
}

export default GeminiKeysManager;
