import { useState, useEffect, useCallback, memo, useRef } from "react";
import { allTranscriptionModels, DEFAULT_TRANSCRIPTION_MODEL, readPreferredModel, recommendedModel, shouldSwitchToRecommended } from "@/lib/transcriptionModels";
import { trainedModelsKnown, useTrainedModels } from "@/hooks/useTrainedModels";
import { LayoutSwitch } from "@/components/ui/LayoutSwitch";
import { Columns3, LayoutGrid, Rows3 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Card } from "@/components/ui/card";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Drawer, DrawerContent, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { Globe, Cpu, Zap, Chrome, Mic, Waves, Server, Power, PowerOff, Loader2, CheckCircle2, XCircle, Copy, Rabbit, Turtle, Settings, ChevronDown, Flame, Download, Sparkles, Link2, KeyRound, Cloud, Monitor, Target, AlertTriangle, BrainCircuit, Square } from "lucide-react";
import { useLocalServer } from "@/hooks/useLocalServer";
import { startLocalTranscriptionServer } from "@/lib/localServerLauncher";
import { useCloudPreferences } from "@/hooks/useCloudPreferences";
import {
  DEFAULT_ENGINE_PANEL_LAYOUT, ENGINE_PANEL_LAYOUTS, ENGINE_PANEL_LAYOUT_KEY,
  enginePanelClasses, isEnginePanelLayout, type EnginePanelLayout,
} from "@/lib/enginePanelLayout";
import { useIsMobile } from "@/hooks/use-mobile";
import { toast } from "@/hooks/use-toast";
import { getApiKey } from "@/lib/keyCrypto";
import { ApiKeyUsagePanel } from "@/components/ApiKeyUsagePanel";
import { GeminiModelSelect, GEMINI_TRANSCRIPTION_MODELS, loadGeminiModel } from "@/components/GeminiModelSelect";
import { GeminiFreeEngineOption, useGeminiFreeAvailability } from "@/components/transcription/GeminiFreeEngineOption";
import { GEMINI_3_FLASH_ENGINE } from "@/lib/transcriptionModels";
import { GeminiHealthCheck } from "@/components/GeminiHealthCheck";
import { GeminiBadge } from "@/components/GeminiBadge";
import { GeminiUsageDialog } from "@/components/GeminiUsageDialog";
import { TranscriptionLanguageControl } from "@/components/TranscriptionLanguageControl";
import { isHebrewOptimizedModel, resolveCudaModel, type SourceLanguage } from "@/lib/transcriptionLanguages";


import { EngineVisibilityMenu } from "@/components/transcription/EngineVisibilityMenu";
import {
  type EngineId, type EnginePrefs,
  isEngineVisible, orderedEngines,
  readLocalEnginePrefs, writeLocalEnginePrefs,
} from "@/lib/enginePrefs";

type Engine = 'openai' | 'groq' | 'google' | 'local' | 'local-server' | 'assemblyai' | 'deepgram' | 'gemini';

interface TranscriptionEngineProps {
  selected: Engine;
  onChange: (engine: Engine) => void;
  sourceLanguage: SourceLanguage;
  onSourceLanguageChange: (lang: SourceLanguage) => void;
  groqKeysText?: string;
  /** Engine that just finished transcription successfully — its card glows bright blue for a few seconds. */
  completedEngine?: Engine | null;
}

const getLocalModelLabel = (): string => {
  const preferred = localStorage.getItem('preferred_local_model');
  if (preferred) return preferred.split('/').pop() || 'Local';
  return 'whisper-tiny';
};

/** המנועים שהמנוע המומלץ מחליף. נמדד: בשיעורי גמרא הוא טוב משניהם, ובעברית רגילה אינו נופל מהם. */
const START_CMD_LOCAL = '.\\scripts\\start-whisper-server.ps1';
const START_CMD_LOVABLE = '.\\scripts\\start-lovable.ps1';


// True remote = not localhost AND server URL is explicitly set to a non-localhost address
const isNonLocalHost = !['localhost', '127.0.0.1'].includes(window.location.hostname);
const hasCustomServerUrl = () => {
  const url = localStorage.getItem('whisper_server_url') || '';
  if (url === '' || url.startsWith('/')) return false;
  return !url.includes('localhost') && !url.includes('127.0.0.1');
};

/** חיבור בין שם הפריסה לציור שלה. */
const LAYOUT_ICONS = {
  wide: Rows3, snug: Square, row: Columns3, mini: LayoutGrid,
} as const;

export const TranscriptionEngine = memo(({ selected, onChange, sourceLanguage, onSourceLanguageChange, groqKeysText = "", completedEngine = null }: TranscriptionEngineProps) => {
  const navigate = useNavigate();
  const isMobile = useIsMobile();
  const { isConnected, serverStatus, checkConnection, startPolling, stopPolling, shutdownServer, warmupServer, preloadModelStream, cancelPreload, modelReady, modelLoading, getBaseUrl } = useLocalServer();
  const { preferences: cloudPrefs, updatePreferences, patchTabSettings, isLoaded: cloudLoaded } = useCloudPreferences();
  const cloudSynced = useRef(false);
  const [isStarting, setIsStarting] = useState(false);
  const [fastMode, setFastMode] = useState(() => localStorage.getItem('cuda_fast_mode') === '1');
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [computeType, setComputeType] = useState(() => localStorage.getItem('cuda_compute_type') || 'int8_float16');
  const [beamSize, setBeamSize] = useState(() => parseInt(localStorage.getItem('cuda_beam_size') || '0'));
  const [noConditionPrev, setNoConditionPrev] = useState(() => localStorage.getItem('cuda_no_condition_prev') === '1');
  const [vadAggressive, setVadAggressive] = useState(() => localStorage.getItem('cuda_vad_aggressive') === '1');

  /**
   * פריסת הפאנל. נשמרת בענן בתוך שדה ההגדרות הכללי, ולכן עוברת
   * גם למחשב אחר — בניגוד להעדפות שנשמרו בדפדפן בלבד.
   */
  const [panelLayout, setPanelLayout] = useState<EnginePanelLayout>(DEFAULT_ENGINE_PANEL_LAYOUT);
  useEffect(() => {
    if (!cloudLoaded) return;
    try {
      const parsed = JSON.parse(cloudPrefs.tab_settings_json || '{}');
      const v = parsed?.[ENGINE_PANEL_LAYOUT_KEY];
      if (isEnginePanelLayout(v)) setPanelLayout(v);
    } catch { /* הגדרות פגומות — נשארים בברירת המחדל */ }
  }, [cloudLoaded, cloudPrefs.tab_settings_json]);

  const chooseLayout = (next: EnginePanelLayout) => {
    setPanelLayout(next);
    patchTabSettings({ [ENGINE_PANEL_LAYOUT_KEY]: next });
  };

  const L = enginePanelClasses(panelLayout);
  const [preset, setPreset] = useState<'fast' | 'balanced' | 'accurate'>(() => (localStorage.getItem('cuda_preset') as 'fast' | 'balanced' | 'accurate') || 'balanced');
  const [cudaModel, setCudaModel] = useState(() => readPreferredModel());
  // הרשימה משותפת לכל המסכים, ובסופה המנועים שאומנו במחשב הזה ואושרו
  const trainedModels = useTrainedModels(isConnected);
  const CUDA_TRANSCRIPTION_MODELS = allTranscriptionModels(trainedModels).map(
    (model) => ({ value: model.value, label: `${model.label} - ${model.hint}` }),
  );

  useEffect(() => {
    if (!cloudLoaded) return;
    try {
      const parsed = JSON.parse(cloudPrefs.tab_settings_json || '{}');
      if (typeof parsed.preferredLocalTranscriptionModel === 'string' && parsed.preferredLocalTranscriptionModel) {
        setCudaModel(parsed.preferredLocalTranscriptionModel);
        localStorage.setItem('preferred_local_model', parsed.preferredLocalTranscriptionModel);
        localStorage.setItem('preferred_local_model_runtime', 'server');
      }
    } catch { /* keep local choice */ }
  }, [cloudLoaded, cloudPrefs.tab_settings_json]);

  const handleCudaModelChange = useCallback((model: string) => {
    // הבורר שולח ערך ריק כשהמנוע השמור עוד לא ברשימה: המנועים המאומנים מגיעים מהשרת
    // רק אחרי שהדף נטען. בלי זה, כל רענון מחק בשקט בחירה של מנוע מאומן.
    if (!model) return;
    setCudaModel(model);
    localStorage.setItem('preferred_local_model', model);
    localStorage.setItem('preferred_local_model_runtime', 'server');
    patchTabSettings({ preferredLocalTranscriptionModel: model });
    toast({ title: 'מודל התמלול נשמר', description: 'הבחירה תישמר אחרי רענון ותסונכרן לענן' });
  }, [patchTabSettings]);

  /*
    המנוע המומלץ במחשב הזה נבחר פעם אחת במקום ברירת המחדל הישנה (03.12.2026, בהחלטת
    המשתמש: הוא מדויק יותר בשיעורי גמרא ובעברית רגילה אינו נופל). מי שבחר מנוע אחר
    נשאר עם בחירתו, ומי שחוזר למהיר בבורר לא יוחלף שוב.

    ובכיוון ההפוך: הבחירה עוברת בענן בין מחשבים. במחשב שאין בו את המנוע המאומן היא
    הייתה נכשלת, ולכן שם נבחר מה שהמחשב הזה ממליץ, בלי לשנות את הבחירה בענן.
  */
  useEffect(() => {
    if (!cloudLoaded || !trainedModelsKnown()) return;
    const recommended = recommendedModel(trainedModels);
    let applied: string | undefined;
    // הסימון כולל את הגרסה: בגרסה 2 (03.12.2026, בהחלטת המשתמש) מוחלף גם המנוע המדויק
    try { applied = JSON.parse(cloudPrefs.tab_settings_json || '{}').recommendedModelApplied; } catch { /* ריק */ }
    const mark = recommended ? `${recommended}|2` : undefined;
    if (recommended && applied !== mark) {
      patchTabSettings({ recommendedModelApplied: mark });
      // מי שעדיין על המנוע שהומלץ קודם (06.12.2026: אומן מנוע טוב ממנו) עובר לחדש; מי שבחר ביד מנוע אחר — לא
      if (shouldSwitchToRecommended(cudaModel, applied)) {
        setCudaModel(recommended);
        localStorage.setItem('preferred_local_model', recommended);
        localStorage.setItem('preferred_local_model_runtime', 'server');
        patchTabSettings({ preferredLocalTranscriptionModel: recommended, recommendedModelApplied: mark });
        toast({ title: 'נבחר המנוע המומלץ', description: 'המנוע שאומן על שיעורי תורה, הכי מדויק שנמדד. אפשר לחזור למנוע אחר בבורר.' });
      }
      return;
    }
    if (cudaModel.startsWith('lora:') && !trainedModels.some((model) => model.value === cudaModel)) {
      const fallback = recommended || DEFAULT_TRANSCRIPTION_MODEL;
      setCudaModel(fallback);
      localStorage.setItem('preferred_local_model', fallback);
    }
  }, [cloudLoaded, cloudPrefs.tab_settings_json, trainedModels, cudaModel, patchTabSettings]);

  /**
   * החלפת מודל מהסרגל העליון.
   *
   * ההבדל מהבורר שלמטה: שם הבחירה רק נשמרת ל"תמלול הבא", וכאן גם
   * מתחילים לטעון את המודל מיד. בלי זה, החלפה מהירה הייתה חוזרת
   * להמתנה של שלוש-עשרה שניות בדיוק כשלוחצים "תמלל".
   */
  const handleQuickModelSwitch = useCallback((model: string) => {
    handleCudaModelChange(model);
    if (!isConnected) return;
    preloadModelStream(model, undefined, (msg) => setPreloadMsg(msg))
      .then((r) => {
        if (r.ready) {
          toast({ title: 'המודל הוחלף', description: r.elapsed ? `נטען ב-${r.elapsed} שניות` : 'מוכן לתמלול' });
        }
      })
      .catch(() => { /* הבחירה נשמרה; הטעינה תקרה בתמלול הבא */ });
  }, [handleCudaModelChange, isConnected, preloadModelStream]);

  // Sync local state from cloud preferences (handles login from new machine)
  useEffect(() => {
    if (!cloudLoaded || cloudSynced.current) return;
    cloudSynced.current = true;
    setPreset(cloudPrefs.cuda_preset as 'fast' | 'balanced' | 'accurate');
    setFastMode(cloudPrefs.cuda_fast_mode);
    setComputeType(cloudPrefs.cuda_compute_type);
    setBeamSize(cloudPrefs.cuda_beam_size);
    setNoConditionPrev(cloudPrefs.cuda_no_condition_prev);
    setVadAggressive(cloudPrefs.cuda_vad_aggressive);
    setParagraphThreshold(cloudPrefs.cuda_paragraph_threshold);
    setPreloadMode(cloudPrefs.cuda_preload_mode as 'preload' | 'direct');
    setCloudSaveMode(cloudPrefs.cuda_cloud_save as 'immediate' | 'text-only' | 'skip');
  }, [cloudLoaded, cloudPrefs]);

  // רוחב החיפוש עשוי להשתנות אחרי הטעינה (העברה חד-פעמית ל-5, 09.12.2026) — שהבחירה במסך תתעדכן
  useEffect(() => {
    if (cloudLoaded) setBeamSize(cloudPrefs.cuda_beam_size);
  }, [cloudLoaded, cloudPrefs.cuda_beam_size]);

  const applyPreset = useCallback((p: 'fast' | 'balanced' | 'accurate') => {
    setPreset(p);
    const presets = {
      fast:     { fastMode: true,  beamSize: 1, computeType: 'int8_float16', noConditionPrev: true,  vadAggressive: true  },
      balanced: { fastMode: true,  beamSize: 5, computeType: 'int8_float16', noConditionPrev: true,  vadAggressive: false }, // רוחב 5: נמדד 09.12.2026
      accurate: { fastMode: false, beamSize: 5, computeType: 'float16',      noConditionPrev: false, vadAggressive: false },
    };
    const cfg = presets[p];
    setFastMode(cfg.fastMode);
    setBeamSize(cfg.beamSize);
    setComputeType(cfg.computeType);
    setNoConditionPrev(cfg.noConditionPrev);
    setVadAggressive(cfg.vadAggressive);
    updatePreferences({
      cuda_preset: p,
      cuda_fast_mode: cfg.fastMode,
      cuda_beam_size: cfg.beamSize,
      cuda_compute_type: cfg.computeType,
      cuda_no_condition_prev: cfg.noConditionPrev,
      cuda_vad_aggressive: cfg.vadAggressive,
    });
    const labels = { fast: '⚡ מהיר — מהירות מקסימלית', balanced: '⚖️ מאוזן — ברירת מחדל', accurate: '🎯 מדויק — דיוק מקסימלי' };
    toast({ title: `ערכת תמלול: ${labels[p]}` });
  }, [updatePreferences]);
  const [isWarmingUp, setIsWarmingUp] = useState(false);
  const [preloadMode, setPreloadMode] = useState<'preload' | 'direct'>(() => (localStorage.getItem('cuda_preload_mode') as 'preload' | 'direct') || 'preload');
  const [preloadMsg, setPreloadMsg] = useState('');
  const [cloudSaveMode, setCloudSaveMode] = useState<'immediate' | 'text-only' | 'skip'>(() => (localStorage.getItem('cuda_cloud_save') as 'immediate' | 'text-only' | 'skip') || 'immediate');
  const [paragraphThreshold, setParagraphThreshold] = useState(() => parseFloat(localStorage.getItem('cuda_paragraph_threshold') || '0'));
  const [serverUrl, setServerUrl] = useState(() => localStorage.getItem('whisper_server_url') || '');
  const [apiKey, setApiKey] = useState(() => getApiKey('whisper_api_key'));
  const [ollamaUrl, setOllamaUrl] = useState(() => localStorage.getItem('ollama_base_url') || '');
  const [groqUsageOpen, setGroqUsageOpen] = useState(false);
  const [groqMaxUsagePct, setGroqMaxUsagePct] = useState(0);
  const [geminiModel, setGeminiModel] = useState<string>(() => {
    try {
      const saved = `google/${(localStorage.getItem('gemini_transcription_model') || 'gemini-2.5-flash').replace(/^google\//, '')}`;
      // גרסה שנשמרה מהרשימה הישנה ושהשרת לא מכיר (3 Flash, 3.1 Pro) — בפועל תומללה בגרסת ברירת המחדל; מציגים את האמת
      if (GEMINI_TRANSCRIPTION_MODELS.some((m) => m.value === saved)) return saved;
      localStorage.setItem('gemini_transcription_model', 'gemini-2.5-flash');   // כדי שגם מסלול השליחה (Index) ישלח את מה שמוצג
      return 'google/gemini-2.5-flash';
    }
    catch { return 'google/gemini-2.5-flash'; }
  });
  const handleGeminiModelChange = useCallback((v: string) => {
    setGeminiModel(v);
    try { localStorage.setItem('gemini_transcription_model', v.replace(/^google\//, '')); } catch { /* noop */ }
    window.dispatchEvent(new Event('gemini-transcription-model-changed'));
  }, []);

  const geminiFreeAvailability = useGeminiFreeAvailability();
  const geminiFreeSelected = geminiModel === GEMINI_3_FLASH_ENGINE.value;

  const groqUsageColorClass = groqMaxUsagePct > 80
    ? "text-red-600"
    : groqMaxUsagePct > 50
      ? "text-amber-500"
      : "text-blue-900";

  // "True remote" = non-localhost site + custom remote URL configured
  // If on Lovable but targeting localhost:3000, that's local-via-web, NOT remote
  const isRemoteAccess = isNonLocalHost && hasCustomServerUrl();

  // When user selects CUDA server — single check first, poll only if server responds
  useEffect(() => {
    if (selected === 'local-server') {
      checkConnection().then(ok => {
        if (ok) {
          setIsStarting(false);
          startPolling(10000);
        }
      });
      return () => stopPolling();
    } else {
      stopPolling();
      setIsStarting(false);
    }
  }, [selected, checkConnection, startPolling, stopPolling]);

  // Clear isStarting when connection succeeds
  useEffect(() => {
    if (isConnected && isStarting) {
      setIsStarting(false);
    }
  }, [isConnected, isStarting]);

  // Auto-preload model when connected + preload mode
  useEffect(() => {
    if (selected === 'local-server' && isConnected && preloadMode === 'preload' && !modelReady && !modelLoading) {
      const modelForLanguage = resolveCudaModel(sourceLanguage, localStorage.getItem('preferred_local_model'));
      preloadModelStream(modelForLanguage, undefined, (msg) => setPreloadMsg(msg)).then((r) => {
        if (r.ready) {
          toast({ title: '✅ המודל מוכן!', description: r.elapsed ? `נטען ב-${r.elapsed}s` : 'המודל טעון ומוכן לתמלול' });
        }
        setPreloadMsg('');
      }).catch(() => setPreloadMsg(''));
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, isConnected, preloadMode, sourceLanguage]);

  const handleStartServer = useCallback(async () => {
    setIsStarting(true);
    try {
      const data = await startLocalTranscriptionServer();
      toast({
        title: "🚀 השרת מופעל!",
        description: data.message === 'already running'
          ? `השרת כבר רץ בפורט ${data.port}, ממתין לחיבור...`
          : `השרת עולה בפורט ${data.port}, ממתין לחיבור...`,
      });
      startPolling(3000, 120000);
      setTimeout(() => setIsStarting(false), 120000);
    } catch (err) {
      toast({
        title: "שגיאה בהפעלת השרת",
        description: err instanceof Error ? err.message : "לא ניתן להפעיל את השרת המקומי.",
        variant: "destructive",
      });
      setIsStarting(false);
    }
  }, [startPolling]);

  // אילו מנועים להציג ובאיזה סדר. נקרא מקומית כדי שהמסך לא
  // יהבהב לפני שההעדפות נטענות.
  const [enginePrefs, setEnginePrefs] = useState<EnginePrefs>(readLocalEnginePrefs);
  const updateEnginePrefs = useCallback((next: EnginePrefs) => {
    setEnginePrefs(next);
    writeLocalEnginePrefs(next);
  }, []);
  const shows = useCallback(
    (id: EngineId) => isEngineVisible(id, enginePrefs, selected),
    [enginePrefs, selected],
  );

  return (
    <Card className="p-5 shadow-sm border-border/60" dir="rtl">
      <div className="mb-3 flex items-center justify-between">
        <EngineVisibilityMenu
          prefs={enginePrefs}
          onChange={updateEnginePrefs}
          selected={selected}
        />
        <h2 className="text-base font-semibold text-right text-foreground">בחר מנוע תמלול</h2>
      </div>
      
      <div className="mb-3">
        <h3 className="text-xs font-medium mb-2 text-right text-muted-foreground tracking-wide flex items-center justify-end gap-1"><Cloud className="w-3 h-3 text-[#0f1e43]" /> מנועים אונליין</h3>
        <RadioGroup value={selected} onValueChange={(value) => onChange(value as Engine)}>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {/* הסדר מגיע מההעדפות, והמוסתרים מסוננים. הסינון כאן
                ולא בתוך המפה, כדי שלא יישארו חורים בפריסה. */}
            {(() => {
              const cards = [
                { id: 'groq' as Engine, icon: Zap, label: 'Groq', sub: 'whisper-large-v3-turbo' },
                { id: 'openai' as Engine, icon: Globe, label: 'OpenAI', sub: 'whisper-1' },
                { id: 'google' as Engine, icon: Chrome, label: 'Google', sub: 'Speech-to-Text' },
                { id: 'assemblyai' as Engine, icon: Mic, label: 'AssemblyAI', sub: 'Universal' },
                { id: 'deepgram' as Engine, icon: Waves, label: 'Deepgram', sub: 'nova-2' },
                { id: 'gemini' as Engine, icon: Sparkles, label: 'Gemini', sub: 'Google AI · Audio' },
              ];
              const rank = orderedEngines(enginePrefs);
              return cards
                .filter((c) => shows(c.id as EngineId))
                .sort((a, b) => rank.indexOf(a.id as EngineId) - rank.indexOf(b.id as EngineId));
            })().map(({ id, icon: Icon, label, sub }) => (
              <Label
                key={id}
                htmlFor={id}
                className={`relative flex flex-col items-center justify-center p-2.5 border rounded-xl cursor-pointer transition-all duration-150 hover:border-primary/60 hover:shadow-sm ${
                  completedEngine === id
                    ? 'border-sky-400 bg-sky-400/10 shadow-[0_0_18px_2px_rgba(56,189,248,0.55)] ring-2 ring-sky-400/70 animate-pulse'
                    : selected === id ? 'border-primary bg-primary/5 shadow-sm ring-1 ring-primary/20' : 'border-border/50 bg-card'
                }`}
              >
                <RadioGroupItem value={id} id={id} className="sr-only" />
                {id === 'groq' && (
                  isMobile ? (
                    <Drawer open={groqUsageOpen} onOpenChange={setGroqUsageOpen}>
                      <DrawerTrigger asChild>
                        <button
                          type="button"
                          aria-label="מידע ניצול מפתחות Groq"
                          title="ניצול מפתחות Groq"
                          className="absolute top-1.5 left-1.5 z-10 rounded-md p-1 hover:bg-primary/10"
                          onClick={(e) => {
                            e.stopPropagation();
                          }}
                        >
                          <Settings className={`h-3.5 w-3.5 ${groqUsageColorClass}`} />
                        </button>
                      </DrawerTrigger>
                      <DrawerContent dir="rtl" className="max-h-[80vh]">
                        <DrawerHeader className="pb-2">
                          <DrawerTitle className="flex items-center justify-center gap-2 text-sm">
                            <KeyRound className={`h-4 w-4 ${groqUsageColorClass}`} />
                            ניצול מפתחות Groq (24 שעות)
                          </DrawerTitle>
                        </DrawerHeader>
                        <div className="px-4 pb-4 overflow-y-auto">
                          <ApiKeyUsagePanel
                            provider="groq"
                            keysText={groqKeysText}
                            onUsageLevelChange={setGroqMaxUsagePct}
                          />
                        </div>
                      </DrawerContent>
                    </Drawer>
                  ) : (
                    <Popover open={groqUsageOpen} onOpenChange={setGroqUsageOpen}>
                      <PopoverTrigger asChild>
                        <button
                          type="button"
                          aria-label="מידע ניצול מפתחות Groq"
                          title="ניצול מפתחות Groq"
                          className="absolute top-1.5 left-1.5 z-10 rounded-md p-1 hover:bg-primary/10"
                          onClick={(e) => {
                            e.stopPropagation();
                          }}
                        >
                          <Settings className={`h-3.5 w-3.5 ${groqUsageColorClass}`} />
                        </button>
                      </PopoverTrigger>
                      <PopoverContent className="w-[min(92vw,30rem)] max-h-[70vh] overflow-y-auto" side="bottom" align="end" sideOffset={8} dir="rtl">
                        <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
                          <KeyRound className={`h-4 w-4 ${groqUsageColorClass}`} />
                          ניצול מפתחות Groq (24 שעות)
                        </div>
                        <ApiKeyUsagePanel
                          provider="groq"
                          keysText={groqKeysText}
                          onUsageLevelChange={setGroqMaxUsagePct}
                        />
                      </PopoverContent>
                    </Popover>
                  )
                )}
                {id === 'gemini' && <GeminiUsageDialog />}
                <Icon className="w-5 h-5 mb-1.5 text-primary/80" />
                <span className="font-medium text-xs leading-tight flex items-center gap-1">
                  {label}
                  {id === 'gemini' && <GeminiBadge size={11} />}
                </span>
                <span className="text-[9px] text-muted-foreground mt-0.5 leading-tight">
                  {id === 'gemini' && geminiFreeSelected ? `${GEMINI_3_FLASH_ENGINE.label} · חינם` : sub}
                </span>
                {id === 'gemini' && selected === 'gemini' && (
                  <div
                    className="mt-2 w-full"
                    onClick={(e) => e.preventDefault()}
                    onMouseDown={(e) => e.stopPropagation()}
                  >
                    <GeminiFreeEngineOption
                      selected={geminiFreeSelected}
                      onSelect={() => handleGeminiModelChange(GEMINI_3_FLASH_ENGINE.value)}
                    />
                    <GeminiModelSelect
                      value={geminiModel}
                      onChange={handleGeminiModelChange}
                      models={GEMINI_TRANSCRIPTION_MODELS}
                      disabledValues={geminiFreeAvailability === 'no-key' && !geminiFreeSelected ? [GEMINI_3_FLASH_ENGINE.value] : undefined}
                      compact
                      className="w-full h-7 text-[10px]"
                    />
                    <GeminiHealthCheck model={geminiModel} />
                  </div>
                )}
              </Label>
            ))}
          </div>
        </RadioGroup>
      </div>




      <div>
        <h3 className="text-xs font-medium mb-2 text-right text-muted-foreground tracking-wide flex items-center justify-end gap-1"><Monitor className="w-3 h-3 text-[#0f1e43]" /> מנועים מקומיים</h3>
        <RadioGroup value={selected} onValueChange={(value) => onChange(value as Engine)}>
          {/* אותה פריסה בדיוק כמו המנועים האונליין. קודם היו כאן
              שתי עמודות בלבד, ולכן כל כרטיס היה רחב פי שלושה
              מהאחרים — אותו תוכן, גודל אחר. */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {shows('local-server') && (
            <Label 
              htmlFor="local-server" 
              className={`flex flex-col items-center justify-center p-2.5 border rounded-xl cursor-pointer transition-all duration-150 hover:border-primary/60 hover:shadow-sm relative ${
                completedEngine === 'local-server'
                  ? 'border-sky-400 bg-sky-400/10 shadow-[0_0_18px_2px_rgba(56,189,248,0.55)] ring-2 ring-sky-400/70 animate-pulse'
                  : selected === 'local-server' ? 'border-primary bg-primary/5 shadow-sm ring-1 ring-primary/20' : 'border-border/50 bg-card'
              }`}
            >
              <RadioGroupItem value="local-server" id="local-server" className="sr-only" />
              <div className="absolute top-1.5 left-1.5">
                {isConnected ? (
                  <CheckCircle2 className="w-3 h-3 text-green-500" />
                ) : isStarting ? (
                  <Loader2 className="w-3 h-3 text-amber-500 animate-spin" />
                ) : (
                  <XCircle className="w-3 h-3 text-red-400/70" />
                )}
              </div>
              <Server className="w-5 h-5 mb-1.5 text-primary/80" />
              <span className="font-medium text-xs flex items-center gap-1">שרת CUDA <Monitor className="w-3 h-3 text-[#0f1e43]" /></span>
              <span className="text-[9px] text-muted-foreground mt-0.5">GPU + ivrit-ai + faster-whisper</span>
              <Badge variant="secondary" className="mt-1 text-[9px] px-1.5 py-0 h-4">
                מומלץ לעברית 🇮🇱
              </Badge>
            </Label>
            )}

            {shows('local') && (
            <Label 
              htmlFor="local" 
              className={`flex flex-col items-center justify-center p-2.5 border rounded-xl cursor-pointer transition-all duration-150 hover:border-primary/60 hover:shadow-sm ${
                completedEngine === 'local'
                  ? 'border-sky-400 bg-sky-400/10 shadow-[0_0_18px_2px_rgba(56,189,248,0.55)] ring-2 ring-sky-400/70 animate-pulse'
                  : selected === 'local' ? 'border-primary bg-primary/5 shadow-sm ring-1 ring-primary/20' : 'border-border/50 bg-card'
              }`}
            >
              <RadioGroupItem value="local" id="local" className="sr-only" />
              <Cpu className="w-5 h-5 mb-1.5 text-primary/80" />
              <span className="font-medium text-xs">דפדפן (ONNX)</span>
              <span className="text-[9px] text-muted-foreground mt-0.5">IndexedDB / WebGPU</span>
              <Badge variant="secondary" className="mt-1 text-[9px] px-1.5 py-0 h-4">
                מודל: {getLocalModelLabel()}
              </Badge>
            </Label>
            )}
          </div>
        </RadioGroup>
      </div>

      {/* Server status panel - shown when CUDA engine selected */}
      {selected === 'local-server' && (
        <div className="mt-3 rounded-lg border p-3 space-y-2 bg-muted/30">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {isConnected ? (
                <>
                  <span className="relative flex h-2.5 w-2.5">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-75" />
                    <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-green-500" />
                  </span>
                  <span className="text-xs text-green-600 dark:text-green-400 font-medium">מחובר</span>
                  {serverStatus?.device && (
                    <Badge variant="outline" className="text-[10px]">
                      {serverStatus.device === 'cuda' ? `GPU ${serverStatus.gpu || ''}` : serverStatus.device}
                    </Badge>
                  )}
                  {/* החלפת מודל מהירה, במקום שבו רואים מה טעון עכשיו.
                      קודם הייתה כאן תגית שמראה בלבד, והחלפה דרשה לגלול
                      למטה — ולכן בפועל לא החליפו. */}
                  <Select value={cudaModel} onValueChange={handleQuickModelSwitch}>
                    <SelectTrigger
                      className="h-6 text-[10px] px-2 py-0 w-auto gap-1 border-dashed"
                      dir="rtl"
                      aria-label="החלפת מודל תמלול מהירה"
                    >
                      {/* השם נכתב כאן ולא נלקח מהפריט הנבחר, כי הפריט
                          נושא גם את הסימון "טעון עכשיו" — והוא היה
                          נגרר אל הסרגל ומאריך אותו בלי סיבה. */}
                      <span className="truncate max-w-[150px]">
                        {CUDA_TRANSCRIPTION_MODELS.find((m) => m.value === cudaModel)?.label.split(' - ')[0]
                          ?? cudaModel.split('/').pop()}
                      </span>
                    </SelectTrigger>
                    <SelectContent dir="rtl" align="end">
                      {CUDA_TRANSCRIPTION_MODELS.map((model) => (
                        <SelectItem key={model.value} value={model.value} className="text-xs">
                          {model.label}
                          {/* "טעון" פירושו נמצא בכרטיס המסך ברגע זה, ולא
                              "זה המודל שהשרת זוכר". ההבדל חשוב: המנוע
                              משתחרר לבד אחרי עשר דקות בלי שימוש, ושם
                              המודל נשאר רשום גם אחרי שהוא כבר לא שם. */}
                          {modelReady && serverStatus?.current_model === model.value && (
                            <span className="text-[10px] text-green-600 mr-1">● טעון עכשיו</span>
                          )}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {/* מוצג רק כשבאמת יש מנוע אחר בכרטיס המסך — אחרת זאת
                      אזהרה על התנגשות שאינה קיימת. */}
                  {modelReady && serverStatus?.current_model && serverStatus.current_model !== cudaModel && (
                    <Badge variant="outline" className="text-[10px] text-amber-600 border-amber-300">
                      טעון כרגע: {serverStatus.current_model.split('/').pop()}
                    </Badge>
                  )}
                  {/* המלכודת: בזיהוי אוטומטי המערכת מתעלמת מהמודל שנבחר
                      כאן ועוברת לוויספר הכללי, מפני שמודל עברי אינו מתאים
                      לשפה שעוד לא ידועה. זה הגיוני — אבל זה קרה בשקט.
                      נמדד על 20 קטעים מאומתים: 80.5 אחוז הצלחה עם המודל
                      העברי מול 69.9 אחוז עם הכללי. */}
                  {sourceLanguage !== 'he' && isHebrewOptimizedModel(cudaModel) && (
                    <Badge
                      variant="outline"
                      className="text-[10px] text-rose-600 border-rose-300 bg-rose-50 dark:bg-rose-950/30"
                      title="נמדד: המודל העברי מדייק ב-80.5 אחוז מול 69.9 אחוז של הכללי"
                    >
                      ⚠ בזיהוי אוטומטי לא ישתמשו במודל העברי — קבע שפה עברית
                    </Badge>
                  )}
                  {/* Model status badge */}
                  {modelReady ? (
                    <Badge variant="outline" className="text-[10px] bg-green-50 text-green-700 dark:bg-green-900/30 dark:text-green-400 border-green-300">
                      <Sparkles className="w-3 h-3 ml-1" />
                      מודל מוכן
                    </Badge>
                  ) : modelLoading ? (
                    <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400 border-amber-300">
                      <Loader2 className="w-3 h-3 ml-1 animate-spin" />
                      טוען מודל...
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-[10px] bg-gray-50 text-gray-600 dark:bg-gray-800 dark:text-gray-400">
                      מודל לא טעון
                    </Badge>
                  )}
                </>
              ) : (
                <>
                  <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
                  <span className="text-xs text-red-500 font-medium">
                    {isStarting ? 'מחכה לשרת...' : isRemoteAccess ? 'נדרשת כתובת מרחוק' : 'לא מחובר — הפעל שרת CUDA'}
                  </span>
                </>
              )}
            </div>
            {!isConnected ? (
              isRemoteAccess ? (
                <Button
                  size="sm"
                  variant="outline"
                  className="gap-1.5 text-xs h-7"
                  onClick={(e) => {
                    e.preventDefault();
                    setAdvancedOpen(true);
                  }}
                >
                  <Link2 className="w-3.5 h-3.5" />
                  הגדר כתובת שרת
                </Button>
              ) : isNonLocalHost ? (
                <Button
                  size="sm"
                  variant="default"
                  className="gap-1.5 text-xs h-7"
                  onClick={(e) => {
                    e.preventDefault();
                    void handleStartServer();
                  }}
                >
                  {isStarting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Power className="w-3.5 h-3.5" />
                  )}
                  {isStarting ? 'מפעיל...' : 'הפעל שרת'}
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="default"
                  className="gap-1.5 text-xs h-7"
                  onClick={(e) => {
                    e.preventDefault();
                    handleStartServer();
                  }}
                >
                  {isStarting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Power className="w-3.5 h-3.5" />
                  )}
                  {isStarting ? 'ממתין לחיבור...' : 'הפעל שרת'}
                </Button>
              )
            ) : (
              <Button
                size="sm"
                variant="outline"
                className="gap-1.5 text-xs h-7 text-destructive border-destructive/40 hover:bg-destructive/10"
                onClick={async (e) => {
                  e.preventDefault();
                  if (isNonLocalHost && window.location.protocol === 'https:') {
                    await shutdownServer();
                    setIsStarting(false);
                    stopPolling();
                    toast({ title: 'החיבור נוקה', description: 'כיבוי שרת מקומי מתוך דפדפן מאובטח חסום על ידי הדפדפן.' });
                    return;
                  }
                  // Try launcher stop (works from Lovable via PNA)
                  try {
                    await fetch('http://localhost:8764/stop', {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({ target: 'whisper' }),
                      signal: AbortSignal.timeout(15000),
                    });
                  } catch {
                    // Tray not available — fall through to direct shutdown
                  }
                  await shutdownServer();
                  setIsStarting(false);
                  stopPolling();
                  toast({ title: "השרת נכבה", description: "שרת ה-CUDA כובה" });
                }}
              >
                <PowerOff className="w-3.5 h-3.5" />
                כבה שרת
              </Button>
            )}
          </div>
          {!isConnected && !isRemoteAccess && !isNonLocalHost && (
            <div className="text-[11px] text-muted-foreground space-y-1 border-t pt-2">
              <p>הפעל בטרמינל:</p>
              <div className="flex items-center gap-1">
                <code className="flex-1 bg-background px-2 py-1 rounded text-[11px] font-mono border select-all">
                  {START_CMD_LOCAL}
                </code>
                <Button variant="ghost" size="sm" className="h-6 w-6 p-0" onClick={(e) => { e.preventDefault(); navigator.clipboard.writeText(START_CMD_LOCAL); toast({ title: 'הועתק', description: 'הפקודה הועתקה ללוח' }); }}>
                  <Copy className="w-3 h-3" />
                </Button>
              </div>
            </div>
          )}
          {!isConnected && !isRemoteAccess && isNonLocalHost && (
            <div className="text-[11px] text-muted-foreground space-y-1.5 border-t pt-2">
              <p className="font-medium flex items-center gap-1"><Monitor className="w-3.5 h-3.5 text-[#0f1e43] flex-shrink-0" /> עובד מול פורט מקומי שנבחר אוטומטית</p>
              <p className="text-muted-foreground">
                לחץ "הפעל שרת" — האפליקציה תנסה להפעיל את השרת דרך ה-tray (פורט 8764).
                אם ה-tray לא פועל, הפעל ידנית:
              </p>
              <div className="flex items-center gap-1">
                <code className="flex-1 bg-background px-2 py-1 rounded text-[11px] font-mono border select-all">
                  .\scripts\start-whisper-server.ps1
                </code>
                <Button variant="ghost" size="sm" className="h-6 w-6 p-0" onClick={(e) => { e.preventDefault(); navigator.clipboard.writeText('.\\scripts\\start-whisper-server.ps1'); toast({ title: 'הועתק', description: 'הפקודה הועתקה ללוח' }); }}>
                  <Copy className="w-3 h-3" />
                </Button>
              </div>
            </div>
          )}
          {!isConnected && isRemoteAccess && (
            <div className="text-[11px] text-amber-600 dark:text-amber-400 space-y-1.5 border-t pt-2">
              <p className="font-medium">📡 גישה מרחוק — נדרשת כתובת שרת</p>
              <p className="text-muted-foreground">פתח הגדרות מתקדמות למטה והזן את כתובת שרת ה-Whisper שקיבלת מ-start-remote.ps1</p>
            </div>
          )}
        </div>
      )}

      {/*
        שלושת החלקים האלה היו זה מתחת לזה ברוחב מלא, וכל אחד תפס
        שורה שלמה. במסך רחב זה יצר עמודה ארוכה עם שטח ריק גדול
        מימין לכל בלוק. הרשת מציבה אותם זה לצד זה, וכל אחד מהם
        הופך לכרטיס עם מסגרת משלו — כך ברור איפה נגמרת החלטה אחת
        ומתחילה הבאה.
      */}
      {selected === 'local-server' && (
        <div className="mt-3 border-t pt-3" dir="rtl">

        {/* בורר הפריסה. הרכיב משותף עם שאר הבוררים בעמוד, כדי
            שכולם יישארו זהים בלי שאף אחד יצטרך לזכור. */}
        <LayoutSwitch
          className="mb-2"
          label="פריסת הגדרות המנוע"
          value={panelLayout}
          onChange={chooseLayout}
          options={ENGINE_PANEL_LAYOUTS.map((l) => ({
            id: l.id,
            label: l.label,
            hint: l.hint,
            icon: LAYOUT_ICONS[l.id],
          }))}
        />

        <div className={L.wrap}>

        <div className={L.card}>
          <Label className={L.label}>מודל התמלול</Label>
          <Select value={cudaModel} onValueChange={handleCudaModelChange}>
            <SelectTrigger className={`w-full text-right ${panelLayout === "mini" ? "h-8 text-xs" : "h-10"}`} dir="rtl" aria-label="בחירת מודל CUDA לתמלול">
              <SelectValue placeholder="בחר מודל תמלול" />
            </SelectTrigger>
            <SelectContent dir="rtl" align="end">
              {CUDA_TRANSCRIPTION_MODELS.map((model) => (
                <SelectItem key={model.value} value={model.value}>{model.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className={L.hint}>ישמש בתמלול הבא, ונשמר גם בענן.</p>
        </div>

        {isConnected && (
        <div className={L.card}>
          <div className={L.body}>
          <Label className={L.label}>מתי המודל נטען</Label>
          <div className={L.group}>
            <Button
              variant={preloadMode === 'preload' ? 'default' : 'outline'}
              size="sm"
              className={`${L.button} ${preloadMode === 'preload' ? 'bg-blue-500 hover:bg-blue-600 text-white' : ''}`}
              onClick={(e) => {
                e.preventDefault();
                setPreloadMode('preload');
                updatePreferences({ cuda_preload_mode: 'preload' });
                toast({ title: '📦 מצב טעינה מראש', description: 'המודל ייטען אוטומטית ברגע שהשרת מחובר' });
              }}
            >
              <Download className="w-3.5 h-3.5" />
              טען מראש
            </Button>
            <Button
              variant={preloadMode === 'direct' ? 'default' : 'outline'}
              size="sm"
              className={`${L.button} ${preloadMode === 'direct' ? 'bg-blue-500 hover:bg-blue-600 text-white' : ''}`}
              onClick={(e) => {
                e.preventDefault();
                setPreloadMode('direct');
                updatePreferences({ cuda_preload_mode: 'direct' });
                toast({ title: '⚡ תמלול ישיר', description: 'המודל ייטען רק כשתתחיל לתמלל (חיסכון VRAM)' });
              }}
            >
              <Zap className="w-3.5 h-3.5" />
              תמלל ישיר
            </Button>
          </div>
          </div>
          <p className={L.hint}>
            {preloadMode === 'preload' ? 'המודל נטען ברקע מיד כשהשרת מוכן — תמלול ראשון מהיר' : 'חוסך VRAM — המודל נטען רק כשמתחילים לתמלל'}
          </p>

          {/* Manual preload / progress */}
          {!modelReady && !modelLoading && (
            <Button
              variant="outline"
              size="sm"
              className="w-full gap-1.5 text-xs h-8"
              onClick={async (e) => {
                e.preventDefault();
                setPreloadMsg('מתחיל טעינה...');
                try {
                  const r = await preloadModelStream(undefined, undefined, (msg) => setPreloadMsg(msg));
                  if (r.ready) {
                    toast({ title: '✅ המודל מוכן!', description: r.elapsed ? `נטען ב-${r.elapsed}s` : 'מוכן לתמלול' });
                  }
                } catch {
                  toast({ title: '❌ טעינה נכשלה', variant: 'destructive' });
                }
                setPreloadMsg('');
              }}
            >
              <Download className="w-3.5 h-3.5" />
              טען מודל עכשיו
            </Button>
          )}
          {modelLoading && preloadMsg && (
            <div className="flex items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/5 p-2 text-xs text-amber-700 dark:text-amber-400">
              <div className="flex min-w-0 items-center gap-2">
                <Loader2 className="w-3.5 h-3.5 animate-spin flex-shrink-0" />
                <span className="truncate">{preloadMsg}</span>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 shrink-0 gap-1 border-destructive/40 px-2 text-xs text-destructive hover:bg-destructive/10"
                onClick={async (event) => {
                  event.preventDefault();
                  setPreloadMsg('מבטל טעינה...');
                  setPreloadMode('direct');
                  updatePreferences({ cuda_preload_mode: 'direct' });
                  await cancelPreload();
                  setPreloadMsg('');
                  toast({ title: 'טעינת המודל נעצרת', description: 'הזיכרון ישוחרר מיד כששלב הטעינה הנוכחי יסתיים' });
                }}
              >
                <Square className="h-3 w-3" />
                עצור
              </Button>
            </div>
          )}
        </div>
        )}

        {/* ערכת התמלול — תופסת את כל הרוחב, כי יש בה שלוש אפשרויות */}
        <div className={`${L.card} ${panelLayout === "wide" || panelLayout === "snug" ? "lg:col-span-2" : ""}`}>
          <div className={L.body}>
          <Label className={L.label}>איזון בין מהירות לדיוק</Label>
          <div className={L.group} dir="rtl">
            <Button
              variant={preset === 'fast' ? 'default' : 'outline'}
              size="sm"
              className={`${L.button} ${preset === 'fast' ? 'bg-amber-500 hover:bg-amber-600 text-white' : ''}`}
              onClick={(e) => { e.preventDefault(); applyPreset('fast'); }}
            >
              <Rabbit className="w-3.5 h-3.5" />
              ⚡ מהיר
            </Button>
            <Button
              variant={preset === 'balanced' ? 'default' : 'outline'}
              size="sm"
              className={`${L.button} ${preset === 'balanced' ? 'bg-blue-500 hover:bg-blue-600 text-white' : ''}`}
              onClick={(e) => { e.preventDefault(); applyPreset('balanced'); }}
            >
              <Zap className="w-3.5 h-3.5" />
              מאוזן
            </Button>
            <Button
              variant={preset === 'accurate' ? 'default' : 'outline'}
              size="sm"
              className={`${L.button} ${preset === 'accurate' ? 'bg-emerald-600 hover:bg-emerald-700 text-white' : ''}`}
              onClick={(e) => { e.preventDefault(); applyPreset('accurate'); }}
            >
              <Turtle className="w-3.5 h-3.5" />
              <Target className="w-3 h-3 text-[#0f1e43]" /> מדויק
            </Button>
          </div>
          </div>
          <p className={L.hint}>
            {preset === 'fast' && 'עיבוד מקבילי, beam=1, דילוג שקט אגרסיבי — מהיר פי 3-5'}
            {preset === 'balanced' && 'איזון טוב בין מהירות לדיוק — ברירת מחדל מומלצת'}
            {preset === 'accurate' && 'עיבוד סדרתי, beam=5, הקשר מלא — דיוק מקסימלי'}
          </p>
        </div>

        </div>
        </div>
      )}

      {/* Advanced CUDA settings — only for CUDA engine */}
      {selected === 'local-server' && (
        <Collapsible open={advancedOpen} onOpenChange={setAdvancedOpen}>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" size="sm" className="w-full mt-2 gap-1.5 text-xs h-7 text-muted-foreground">
              <Settings className="w-3.5 h-3.5" />
              הגדרות מתקדמות
              <ChevronDown className={`w-3 h-3 transition-transform ${advancedOpen ? 'rotate-180' : ''}`} />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <div className="mt-2 space-y-3 rounded-lg border p-3 bg-muted/20 text-sm">

              {/* Compute Type */}
              <div className="space-y-1">
                <Label className="text-xs font-medium text-right block">סוג חישוב (Compute Type)</Label>
                <Select value={computeType} onValueChange={(v) => { setComputeType(v); updatePreferences({ cuda_compute_type: v }); }}>
                  <SelectTrigger className="h-8 text-xs" dir="rtl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent dir="rtl">
                    <SelectItem value="int8_float16">int8_float16 — ברירת מחדל (מהיר + איכות טובה)</SelectItem>
                    <SelectItem value="float16">float16 — איכות מקסימלית (VRAM גבוה)</SelectItem>
                    <SelectItem value="int8">int8 — מהיר ביותר (פחות דיוק)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-[10px] text-muted-foreground text-right flex items-center justify-end gap-1"><AlertTriangle className="w-3 h-3 text-[#0f1e43]" /> שינוי סוג חישוב דורש טעינה מחדש של המודל</p>
              </div>

              {/* Beam Size */}
              <div className="space-y-1">
                <Label className="text-xs font-medium text-right block">Beam Size</Label>
                <Select value={String(beamSize)} onValueChange={(v) => { setBeamSize(Number(v)); updatePreferences({ cuda_beam_size: Number(v) }); }}>
                  <SelectTrigger className="h-8 text-xs" dir="rtl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent dir="rtl">
                    <SelectItem value="0">ברירת מחדל (לפי ערכה)</SelectItem>
                    <SelectItem value="1">1 — מהיר ביותר</SelectItem>
                    <SelectItem value="2">2</SelectItem>
                    <SelectItem value="3">3</SelectItem>
                    <SelectItem value="5">5 — מומלץ (נמדד: הכי מדויק)</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-[10px] text-muted-foreground text-right">beam גבוה = דיוק גבוה אבל איטי יותר</p>
              </div>

              {/* Condition on previous text */}
              <div className="flex items-center justify-between gap-2">
                <div className="text-right">
                  <Label className="text-xs font-medium block">ביטול תנאי טקסט קודם</Label>
                  <p className="text-[10px] text-muted-foreground">מונע לולאות הזיה — מומלץ להפעיל</p>
                </div>
                <Switch
                  checked={noConditionPrev}
                  onCheckedChange={(v) => { setNoConditionPrev(v); updatePreferences({ cuda_no_condition_prev: v }); }}
                />
              </div>

              {/* VAD Aggressive */}
              <div className="flex items-center justify-between gap-2">
                <div className="text-right">
                  <Label className="text-xs font-medium block">VAD אגרסיבי</Label>
                  <p className="text-[10px] text-muted-foreground">מדלג מהר על שקט — מאיץ קבצים ארוכים</p>
                </div>
                <Switch
                  checked={vadAggressive}
                  onCheckedChange={(v) => { setVadAggressive(v); updatePreferences({ cuda_vad_aggressive: v }); }}
                />
              </div>

              {/* Vocabulary management */}
              <div className="space-y-1 border-t pt-2">
                <Label className="text-xs font-medium text-right block">מילון ולמידה אישית</Label>
                <Button type="button" variant="outline" size="sm" className="w-full" onClick={() => navigate('/personal-learning?tab=vocabulary')}>
                  נהל אוצר מילים ו-Hotwords
                </Button>
                <p className="text-[10px] text-muted-foreground text-right">המונחים מנוהלים במסך המרכזי ומשותפים לכל מנועי התמלול.</p>
              </div>

              {/* Auto Paragraph Detection */}
              <div className="space-y-1">
                <Label className="text-xs font-medium text-right block">זיהוי פסקאות אוטומטי</Label>
                <Select value={String(paragraphThreshold)} onValueChange={(v) => { setParagraphThreshold(Number(v)); updatePreferences({ cuda_paragraph_threshold: Number(v) }); }}>
                  <SelectTrigger className="h-8 text-xs" dir="rtl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent dir="rtl">
                    <SelectItem value="0">כבוי</SelectItem>
                    <SelectItem value="1">1 שניות שקט</SelectItem>
                    <SelectItem value="1.5">1.5 שניות שקט</SelectItem>
                    <SelectItem value="2">2 שניות שקט</SelectItem>
                    <SelectItem value="3">3 שניות שקט</SelectItem>
                    <SelectItem value="5">5 שניות שקט</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-[10px] text-muted-foreground text-right">מוסיף מעבר פסקה כשיש שקט ארוך — מתאים להרצאות</p>
              </div>

              {/* GPU Warmup */}
              {isConnected && (
                <Button
                  variant="outline"
                  size="sm"
                  className="w-full gap-1.5 text-xs h-8"
                  disabled={isWarmingUp}
                  onClick={async (e) => {
                    e.preventDefault();
                    setIsWarmingUp(true);
                    const t = await warmupServer();
                    setIsWarmingUp(false);
                    toast({ title: t != null ? `🔥 GPU חומם ב-${t}s` : '❌ חימום נכשל', description: t != null ? 'התמלול הראשון יהיה מהיר יותר' : 'ודא שהשרת פועל' });
                  }}
                >
                  {isWarmingUp ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Flame className="w-3.5 h-3.5" />}
                  {isWarmingUp ? 'מחמם GPU...' : 'חמם GPU (Warmup)'}
                </Button>
              )}

              {/* Remote Server URLs */}
              <div className="space-y-2 border-t pt-2">
                <div className="flex items-center gap-1.5">
                  <Link2 className="w-3.5 h-3.5 text-blue-500" />
                  <Label className="text-xs font-medium text-right block">גישה מרחוק — כתובות שרתים</Label>
                </div>
                <div className="space-y-1">
                  <Label className="text-[11px] text-muted-foreground text-right block">כתובת שרת Whisper (CUDA)</Label>
                  <input
                    type="url"
                    className="w-full h-8 text-xs rounded-md border bg-background px-3 text-left dir-ltr font-mono"
                    dir="ltr"
                    placeholder="http://localhost:3000"
                    value={serverUrl}
                    onChange={(e) => {
                      const v = e.target.value.trim();
                      setServerUrl(v);
                      if (v) localStorage.setItem('whisper_server_url', v);
                      else localStorage.removeItem('whisper_server_url');
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-[11px] text-muted-foreground text-right block">מפתח API לשרת (אופציונלי)</Label>
                  <input
                    type="password"
                    className="w-full h-8 text-xs rounded-md border bg-background px-3 text-left dir-ltr font-mono"
                    dir="ltr"
                    placeholder="ריק = ללא הגנה"
                    value={apiKey}
                    onChange={(e) => {
                      const v = e.target.value.trim();
                      setApiKey(v);
                      if (v) localStorage.setItem('whisper_api_key', v);
                      else localStorage.removeItem('whisper_api_key');
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-[11px] text-muted-foreground text-right block">כתובת שרת Ollama (AI עריכה)</Label>
                  <input
                    type="url"
                    className="w-full h-8 text-xs rounded-md border bg-background px-3 text-left dir-ltr font-mono"
                    dir="ltr"
                    placeholder="http://localhost:11434"
                    value={ollamaUrl}
                    onChange={(e) => {
                      const v = e.target.value.trim();
                      setOllamaUrl(v);
                      if (v) localStorage.setItem('ollama_base_url', v);
                      else localStorage.removeItem('ollama_base_url');
                    }}
                  />
                </div>
                <p className="text-[10px] text-muted-foreground text-right">
                  לגישה מרחוק: הפעל <code className="font-mono bg-muted px-1 rounded">scripts\start-remote.ps1</code> במחשב — יקבל כתובות אינטרנט. השאר ריק לשימוש מקומי.
                </p>
              </div>

              {/* Cloud Save Mode */}
              <div className="space-y-1 border-t pt-2">
                <Label className="text-xs font-medium text-right block">שמירה בענן</Label>
                <Select value={cloudSaveMode} onValueChange={(v: 'immediate' | 'text-only' | 'skip') => { setCloudSaveMode(v); updatePreferences({ cuda_cloud_save: v }); }}>
                  <SelectTrigger className="h-8 text-xs" dir="rtl">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent dir="rtl">
                    <SelectItem value="immediate">מלא — טקסט + אודיו לענן</SelectItem>
                    <SelectItem value="text-only">טקסט בלבד — בלי להעלות אודיו</SelectItem>
                    <SelectItem value="skip">מקומי בלבד — ללא ענן כלל</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-[10px] text-muted-foreground text-right">
                  {cloudSaveMode === 'immediate' ? 'התמלול + קובץ האודיו יישמרו בענן' :
                   cloudSaveMode === 'text-only' ? 'רק הטקסט יעלה לענן — מהיר יותר, חוסך נפח' :
                   'הכל נשאר מקומי — תמלול אופליין מלא'}
                </p>
              </div>

            </div>
          </CollapsibleContent>
        </Collapsible>
      )}

      <div className="border-t pt-4 mt-4">
        <TranscriptionLanguageControl
          value={sourceLanguage}
          onChange={onSourceLanguageChange}
          layout={panelLayout}
        />
      </div>
    </Card>
  );
});
