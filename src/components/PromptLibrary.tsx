import { useState, useEffect } from "react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { BookMarked, Plus, Trash2, Save, Search, Loader2, GraduationCap, Briefcase, Newspaper, BookOpen, Stethoscope, Sparkles, Star, Cloud, CloudOff } from "lucide-react";
import { toast } from "@/hooks/use-toast";
import { editTranscriptCloud } from "@/utils/editTranscriptApi";
import { useOllama, isOllamaModel, getOllamaModelName } from "@/hooks/useOllama";
import { supabase } from "@/integrations/supabase/client";
import { useAuth } from "@/contexts/AuthContext";
import { GeminiModelSelect, loadGeminiModel } from "@/components/GeminiModelSelect";

interface PromptLibraryProps {
  text: string;
  onTextChange: (text: string, source: string, customPrompt?: string) => void;
}

interface SavedPrompt {
  id: string;
  label: string;
  prompt: string;
  category: string;
}

const PRESET_CATEGORIES = [
  {
    category: 'אקדמי',
    prompts: [
      { id: 'acad-1', label: 'שכתב כמאמר אקדמי', prompt: 'שכתב את הטקסט הבא בסגנון מאמר אקדמי מחקרי. הוסף מבנה אקדמי, מונחים מקצועיים, וסמן מקומות למקורות.', category: 'אקדמי' },
      { id: 'acad-2', label: 'הוסף ביבליוגרפיה', prompt: 'נתח את הטקסט וציין אילו מקורות ביבליוגרפיים נדרשים. הצע פורמט APA לכל מקור.', category: 'אקדמי' },
      { id: 'acad-3', label: 'צור תקציר מחקרי', prompt: 'צור תקציר (Abstract) מחקרי מהטקסט הבא. 150-250 מילים, כולל: רקע, מטרה, שיטה, ממצאים ומסקנות.', category: 'אקדמי' },
    ]
  },
  {
    category: 'עסקי',
    prompts: [
      { id: 'biz-1', label: 'פרוטוקול ישיבה', prompt: 'הפוך את התמלול הבא לפרוטוקול ישיבה מסודר עם: תאריך, משתתפים, נושאי דיון, החלטות, ומשימות לביצוע.', category: 'עסקי' },
      { id: 'biz-2', label: 'דוח מנהלים', prompt: 'צור דוח מנהלים (Executive Summary) תמציתי מהטקסט. כולל: סיכום מנהלים, נקודות עיקריות, המלצות לפעולה.', category: 'עסקי' },
      { id: 'biz-3', label: 'מייל מקצועי', prompt: 'הפוך את התוכן למייל מקצועי מאורגן עם: שורת נושא, פתיחה, גוף מובנה, וסיום עם קריאה לפעולה.', category: 'עסקי' },
      { id: 'biz-4', label: 'הצעת מחיר', prompt: 'ארגן את התוכן כהצעת מחיר מקצועית עם: סקירה, פירוט שירותים, לוחות זמנים, ותנאים.', category: 'עסקי' },
    ]
  },
  {
    category: 'חדשות ותקשורת',
    prompts: [
      { id: 'news-1', label: 'כתבה חדשותית', prompt: 'שכתב את הטקסט כמאמר חדשותי. פיסקה ראשונה מסכמת (מי, מה, מתי, איפה, למה). שאר הכתבה מפרטת ומעמיקה.', category: 'חדשות ותקשורת' },
      { id: 'news-2', label: 'פוסט לרשתות', prompt: 'צור פוסט אטרקטיבי לרשתות חברתיות מהתוכן. קצר, קליט, עם אמוג\'ים מתאימים והאשטגים.', category: 'חדשות ותקשורת' },
      { id: 'news-3', label: 'הודעה לעיתונות', prompt: 'הפוך את התוכן להודעה לעיתונות מקצועית עם: כותרת, תת-כותרת, גוף, ציטוטים, ופרטי יצירת קשר.', category: 'חדשות ותקשורת' },
    ]
  },
  {
    category: 'חינוך',
    prompts: [
      { id: 'edu-1', label: 'סיכום שיעור', prompt: 'הפוך את התמלול לסיכום שיעור מאורגן עם: נושא ראשי, נקודות מפתח, מושגים חשובים, ושאלות לחזרה.', category: 'חינוך' },
      { id: 'edu-2', label: 'שאלון בחינה', prompt: 'צור 10 שאלות בחינה מהתוכן: 5 שאלות רב-ברירה, 3 שאלות פתוחות, ו-2 שאלות נכון/לא נכון. הוסף תשובות בסוף.', category: 'חינוך' },
      { id: 'edu-3', label: 'מצגת שקפים', prompt: 'חלק את התוכן ל-10 שקפים: כותרת ו-3-5 נקודות לכל שקף. שקף ראשון — כותרת, אחרון — סיכום.', category: 'חינוך' },
      { id: 'edu-4', label: 'מילון מונחים', prompt: 'הפק רשימת מונחים מקצועיים מהטקסט עם הגדרה קצרה לכל מונח. סדר לפי א-ב.', category: 'חינוך' },
    ]
  },
  {
    category: 'רפואי ומשפטי',
    prompts: [
      { id: 'med-1', label: 'סיכום רפואי', prompt: 'ארגן את התמלול כסיכום רפואי מובנה: תלונה עיקרית, רקע רפואי, ממצאים, אבחנה מבדלת, ותוכנית טיפול.', category: 'רפואי ומשפטי' },
      { id: 'legal-1', label: 'פרוטוקול משפטי', prompt: 'ארגן את התמלול כפרוטוקול דיון משפטי: צדדים, טענות, ראיות שהוצגו, והחלטות.', category: 'רפואי ומשפטי' },
      { id: 'legal-2', label: 'סיכום חוזה', prompt: 'הפק סיכום עיקרי תנאים מהטקסט: צדדים, תחולה, התחייבויות, תנאים, ומועדים.', category: 'רפואי ומשפטי' },
    ]
  },
  {
    category: 'יצירתי',
    prompts: [
      { id: 'cre-1', label: 'סיפור קצר', prompt: 'הפוך את התוכן לסיפור קצר מרתק. הוסף תיאורים, דיאלוגים, ובנה עלילה עם התחלה, אמצע וסוף.', category: 'יצירתי' },
      { id: 'cre-2', label: 'שיר', prompt: 'צור שיר מהתוכן הבא. השתמש בדימויים, חרוזים (אופציונלי), ושפה פיוטית. שמור על רוח התוכן.', category: 'יצירתי' },
      { id: 'cre-3', label: 'תסריט', prompt: 'הפוך את התוכן לתסריט (סקריפט) עם: הוראות במה, דיאלוגים, ותיאורי סצנה.', category: 'יצירתי' },
    ]
  },
];

const STORAGE_KEY = 'custom_prompts_library';

const CATEGORY_ICONS: Record<string, React.ReactNode> = {
  'אקדמי': <GraduationCap className="w-3.5 h-3.5" />,
  'עסקי': <Briefcase className="w-3.5 h-3.5" />,
  'חדשות ותקשורת': <Newspaper className="w-3.5 h-3.5" />,
  'חינוך': <BookOpen className="w-3.5 h-3.5" />,
  'רפואי ומשפטי': <Stethoscope className="w-3.5 h-3.5" />,
  'יצירתי': <Sparkles className="w-3.5 h-3.5" />,
  'מותאם אישי': <Star className="w-3.5 h-3.5" />,
};

export const PromptLibrary = ({ text, onTextChange }: PromptLibraryProps) => {
  const [isProcessing, setIsProcessing] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [savedPrompts, setSavedPrompts] = useState<SavedPrompt[]>([]);
  const [newLabel, setNewLabel] = useState("");
  const [newPrompt, setNewPrompt] = useState("");
  const [newCategory, setNewCategory] = useState("");
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [activePrompt, setActivePrompt] = useState<string | null>(null);
  const [selectedEngine, setSelectedEngine] = useState('cloud');
  const [geminiModel, setGeminiModel] = useState<string>(() => loadGeminiModel('prompt_library_gemini_model'));
  /** קטגוריות שהמשתמש קיפל. כל השאר פתוחות. */
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const ollama = useOllama();
  const { user } = useAuth();
  const [cloudSynced, setCloudSynced] = useState(false);

  // Engine options: cloud + each Ollama model
  const engineOptions = [
    { value: 'cloud', label: '☁️ ענן (Gemini)' },
    ...ollama.models.map(m => ({
      value: `ollama:${m.name}`,
      label: `🖥️ ${m.name}`,
    })),
  ];

  // Load: prefer cloud, fallback to localStorage; merge & migrate.
  useEffect(() => {
    let cancelled = false;
    const loadFromLocal = (): SavedPrompt[] => {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (!saved) return [];
      try { return JSON.parse(saved) as SavedPrompt[]; } catch { return []; }
    };

    (async () => {
      const local = loadFromLocal();
      if (!user) {
        if (!cancelled) setSavedPrompts(local);
        return;
      }
      try {
        const { data, error } = await (supabase as any)
          .from('user_prompts')
          .select('id,label,prompt,category')
          .order('created_at', { ascending: true });
        if (error) throw error;
        const cloud: SavedPrompt[] = (data || []).map((r: any) => ({
          id: r.id, label: r.label, prompt: r.prompt, category: r.category,
        }));
        // Migrate any local-only custom prompts to cloud (one-time)
        const cloudLabels = new Set(cloud.map(c => c.label + '||' + c.prompt));
        const toMigrate = local.filter(l => !cloudLabels.has(l.label + '||' + l.prompt));
        if (toMigrate.length > 0) {
          const rows = toMigrate.map(p => ({
            user_id: user.id, label: p.label, prompt: p.prompt, category: p.category,
          }));
          const { data: inserted } = await (supabase as any)
            .from('user_prompts').insert(rows).select('id,label,prompt,category');
          if (inserted) {
            for (const r of inserted) {
              cloud.push({ id: r.id, label: r.label, prompt: r.prompt, category: r.category });
            }
          }
        }
        if (!cancelled) {
          setSavedPrompts(cloud);
          setCloudSynced(true);
          localStorage.setItem(STORAGE_KEY, JSON.stringify(cloud));
        }
      } catch (err) {
        console.warn('[PromptLibrary] cloud load failed, using local:', err);
        if (!cancelled) setSavedPrompts(local);
      }
    })();

    return () => { cancelled = true; };
  }, [user]);

  const persistLocal = (prompts: SavedPrompt[]) => {
    setSavedPrompts(prompts);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prompts));
  };

  const handleSavePrompt = async () => {
    if (!newLabel.trim() || !newPrompt.trim()) {
      toast({ title: "שגיאה", description: "יש למלא שם והנחיה", variant: "destructive" });
      return;
    }
    const baseLabel = newLabel.trim();
    const basePrompt = newPrompt.trim();
    const baseCategory = newCategory.trim() || 'מותאם אישי';

    let savedRow: SavedPrompt | null = null;
    if (user) {
      try {
        const { data, error } = await (supabase as any)
          .from('user_prompts')
          .insert({ user_id: user.id, label: baseLabel, prompt: basePrompt, category: baseCategory })
          .select('id,label,prompt,category')
          .single();
        if (error) throw error;
        savedRow = { id: data.id, label: data.label, prompt: data.prompt, category: data.category };
        setCloudSynced(true);
      } catch (err) {
        console.warn('[PromptLibrary] cloud save failed:', err);
        toast({ title: "שמירה מקומית בלבד", description: "לא ניתן לשמור בענן כרגע", variant: "destructive" });
      }
    }
    if (!savedRow) {
      savedRow = { id: `custom-${Date.now()}`, label: baseLabel, prompt: basePrompt, category: baseCategory };
    }
    persistLocal([...savedPrompts, savedRow]);
    setNewLabel("");
    setNewPrompt("");
    setNewCategory("");
    setShowSaveDialog(false);
    if (!user || !savedRow.id.startsWith('custom-')) {
      toast({ title: "נשמר", description: user ? "ההנחיה נשמרה בענן" : "ההנחיה נשמרה במחשב הזה" });
    }
  };

  const handleDeletePrompt = async (id: string) => {
    if (user && !id.startsWith('custom-')) {
      try {
        const { error } = await (supabase as any).from('user_prompts').delete().eq('id', id);
        if (error) throw error;
      } catch (err) {
        console.warn('[PromptLibrary] cloud delete failed:', err);
        toast({ title: "המחיקה נכשלה", description: "לא ניתן למחוק מהענן כרגע. ההנחיה נשארה בספרייה.", variant: "destructive" });
        return;
      }
    }
    persistLocal(savedPrompts.filter(p => p.id !== id));
    toast({ title: "נמחק", description: "ההנחיה הוסרה מהספרייה" });
  };

  const handleRunPrompt = async (prompt: string, label: string) => {
    if (!text.trim()) {
      toast({ title: "שגיאה", description: "אין טקסט לעריכה", variant: "destructive" });
      return;
    }

    setIsProcessing(true);
    setActivePrompt(label);

    try {
      let resultText: string;

      if (isOllamaModel(selectedEngine)) {
        // Local Ollama execution
        resultText = await ollama.editText({
          text,
          action: 'custom',
          model: getOllamaModelName(selectedEngine),
          customPrompt: prompt,
        });
      } else {
        // Cloud execution via DB proxy → edge function fallback
        resultText = await editTranscriptCloud({
          text, action: 'custom', customPrompt: prompt, model: geminiModel,
        });
      }

      if (resultText) {
        onTextChange(resultText, 'ai-custom', label);
        toast({ title: "הצלחה", description: `"${label}" בוצע בהצלחה` });
      }
    } catch (error) {
      toast({
        title: "שגיאה",
        description: error instanceof Error ? error.message : "שגיאה בביצוע",
        variant: "destructive",
      });
    } finally {
      setIsProcessing(false);
      setActivePrompt(null);
    }
  };

  // Group saved prompts by category
  const savedByCategory = savedPrompts.reduce<Record<string, SavedPrompt[]>>((acc, p) => {
    if (!acc[p.category]) acc[p.category] = [];
    acc[p.category].push(p);
    return acc;
  }, {});

  // Filter by search
  const filterPrompts = <T extends { label: string; prompt: string }>(prompts: T[]): T[] => {
    if (!searchQuery.trim()) return prompts;
    const q = searchQuery.toLowerCase();
    return prompts.filter(p => p.label.toLowerCase().includes(q) || p.prompt.toLowerCase().includes(q));
  };

  const searching = searchQuery.trim() !== '';
  const sections = [
    ...Object.entries(savedByCategory).map(([category, prompts]) => ({
      key: `saved-${category}`, category, mine: true, icon: <Star className="w-3.5 h-3.5" />, prompts: filterPrompts(prompts),
    })),
    ...PRESET_CATEGORIES.map(({ category, prompts }) => ({
      key: category, category, mine: false, icon: CATEGORY_ICONS[category], prompts: filterPrompts(prompts),
    })),
  ].filter(section => section.prompts.length > 0);

  return (
    <Card className="p-6" dir="rtl">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div className="flex flex-wrap items-center gap-2">
          <BookMarked className="w-5 h-5 text-primary" />
          <h2 className="text-xl font-semibold">ספריית הנחיות</h2>
          <Badge variant="secondary" className="text-xs">
            {PRESET_CATEGORIES.reduce((n, c) => n + c.prompts.length, 0) + savedPrompts.length} הנחיות
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select value={selectedEngine} onValueChange={setSelectedEngine}>
            <SelectTrigger className="w-[180px] text-xs" dir="rtl">
              <SelectValue />
            </SelectTrigger>
            <SelectContent dir="rtl">
              <SelectItem value="cloud">☁️ ענן (Gemini)</SelectItem>
              {ollama.models.map(m => (
                <SelectItem key={`ollama:${m.name}`} value={`ollama:${m.name}`}>🖥️ {m.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>

          {selectedEngine === 'cloud' && (
            <GeminiModelSelect
              value={geminiModel}
              onChange={setGeminiModel}
              storageKey="prompt_library_gemini_model"
              compact
            />
          )}

          <Dialog open={showSaveDialog} onOpenChange={setShowSaveDialog}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm">
                <Plus className="w-4 h-4 ml-1" />
                שמור הנחיה חדשה
              </Button>
            </DialogTrigger>
          <DialogContent dir="rtl">
            <DialogHeader>
              <DialogTitle>שמירת הנחיה חדשה</DialogTitle>
            </DialogHeader>
            <div className="space-y-3">
              <div>
                <Label className="text-sm">שם ההנחיה</Label>
                <Input
                  value={newLabel}
                  onChange={(e) => setNewLabel(e.target.value)}
                  placeholder="למשל: תרגום טכני"
                  dir="rtl"
                />
              </div>
              <div>
                <Label className="text-sm">קטגוריה (אופציונלי)</Label>
                <Input
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  placeholder="מותאם אישי"
                  dir="rtl"
                />
              </div>
              <div>
                <Label className="text-sm">הנחיה</Label>
                <Textarea
                  value={newPrompt}
                  onChange={(e) => setNewPrompt(e.target.value)}
                  placeholder="מה לבקש מהבינה המלאכותית..."
                  className="min-h-[100px] text-right"
                  dir="rtl"
                />
              </div>
              <Button onClick={handleSavePrompt} className="w-full">
                <Save className="w-4 h-4 ml-1" />
                שמור
              </Button>
            </div>
          </DialogContent>
        </Dialog>
        </div>
      </div>

      {/* Search */}
      <div className="relative mb-4">
        <Search className="w-4 h-4 absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="חיפוש הנחיה..."
          className="pr-9 text-right"
          dir="rtl"
        />
      </div>

      <ScrollArea dir="rtl" className="h-[500px] pe-2">
        <Accordion
          type="multiple"
          value={sections.map(s => s.key).filter(key => searching || !collapsed.includes(key))}
          onValueChange={open => {
            if (!searching) setCollapsed(sections.map(s => s.key).filter(key => !open.includes(key)));
          }}
          className="space-y-1"
        >
          {sections.map(({ key, category, icon, mine, prompts }) => (
            <AccordionItem key={key} value={key}>
              <AccordionTrigger className="py-2 text-sm font-semibold">
                <span className="flex items-center gap-2">
                  <Badge variant={mine ? 'outline' : 'secondary'} className="text-xs gap-1">{icon} {category}</Badge>
                  <span className="text-xs font-normal text-muted-foreground">{prompts.length}{mine && ' שלך'}</span>
                </span>
              </AccordionTrigger>
              <AccordionContent>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {prompts.map(p => (
                    <div key={p.id} className={`flex items-stretch rounded-lg border transition-colors ${mine ? 'bg-primary/5 hover:bg-primary/10' : 'bg-card hover:bg-accent/40'}`}>
                      <button
                        onClick={() => handleRunPrompt(p.prompt, p.label)}
                        disabled={isProcessing || !text.trim()}
                        className="flex flex-1 min-w-0 items-start gap-2 p-2.5 text-right disabled:opacity-50 disabled:cursor-not-allowed"
                        title={p.prompt}
                      >
                        <span className="mt-0.5 text-primary shrink-0">
                          {activePrompt === p.label ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : icon}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block font-medium text-sm break-words">{p.label}</span>
                          <span className="text-[11px] text-muted-foreground line-clamp-2 leading-snug">{p.prompt}</span>
                        </span>
                      </button>
                      {mine && (
                        <button
                          onClick={() => handleDeletePrompt(p.id)}
                          className="shrink-0 self-start p-2.5 text-destructive"
                          title="מחק"
                          aria-label={`מחק ${p.label}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </ScrollArea>

      {!text.trim() && (
        <p className="text-xs text-muted-foreground text-center mt-3 border-t pt-3">
          יש להזין טקסט כדי להפעיל הנחיות
        </p>
      )}
    </Card>
  );
};
