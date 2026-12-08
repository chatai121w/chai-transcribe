import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import AppSidebar from "./components/AppSidebar";
import AppLayout from "./components/AppLayout";
// Loader2 removed — spinners disabled globally
import { ThemeShortcutListener } from "./components/ThemeShortcutListener";
import TouchHoverReveal from "./components/TouchHoverReveal";
import { DiarizationQueueProvider } from "./contexts/DiarizationQueueContext";
import { CloudPreferencesProvider } from "./hooks/useCloudPreferences";
import { useTheme } from "./hooks/useTheme";
import { debugLog } from "./lib/debugLogger";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { DesignModeProvider } from "./components/design-mode/DesignModeProvider";
import { DesignModeOverlay } from "./components/design-mode/DesignModeOverlay";
import {
  DEV_FLOATING_BUTTONS_EVENT,
  DEV_FLOATING_BUTTONS_STORAGE_KEY,
  loadDevFloatingButtonsVisibility,
  type DevFloatingButtonsVisibility,
} from "./lib/devFloatingButtons";

// Lazy load with logging + auto-reload on stale chunk

/**
 * הפניה שמעבירה הלאה את הנתונים שנשלחו עם המעבר.
 * ההפניה הרגילה זורקת אותם. כך נותקה השוואת מנועי זיהוי הדוברים: שלושת הכפתורים
 * שולחים את התוצאות לכתובת הישנה, וההפניה ממנה לדף ההשוואה איבדה אותן, כך שהדף
 * הציג רק את מה שנשמר בפעם הקודמת (נמצא במיפוי העורך, 02.12.2026).
 */
function RedirectKeepingState({ to }: { to: string }) {
  const location = useLocation();
  return <Navigate to={to} replace state={location.state} />;
}

/** רושם על הדף את הכתובת הנוכחית, כדי ששינוי עיצוב של רכיב אחד יחול רק בדף שלו. */
function PageMarker() {
  const { pathname } = useLocation();
  useLayoutEffect(() => { document.documentElement.dataset.page = pathname; }, [pathname]);
  return null;
}

function lazyWithLog(name: string, factory: () => Promise<{ default: React.ComponentType<any> }>) {
  return lazy(() => {
    const stop = debugLog.time('LazyLoad', name);
    return factory()
      .then(mod => {
        stop();
        return mod;
      })
      .catch(async err => {
        const message = err?.message ?? '';
        const transientFetchFailure = typeof message === 'string' && message.includes('Failed to fetch dynamically imported module');

        debugLog.error('LazyLoad', `❌ Failed: ${name}`, message);

        // Vite/HMR can briefly fail while rebuilding; retry once before hard-failing.
        if (transientFetchFailure) {
          debugLog.info('LazyLoad', `🔁 Retrying lazy import once: ${name}`);
          await new Promise(resolve => setTimeout(resolve, 250));
          try {
            const mod = await factory();
            stop();
            return mod;
          } catch (retryErr) {
            debugLog.error('LazyLoad', `❌ Retry failed: ${name}`, (retryErr as { message?: string })?.message);
          }
        }

        // If chunk fetch failed (stale deploy), reload once.
        const key = `chunk_reload_${name}`;
        if (!sessionStorage.getItem(key)) {
          sessionStorage.setItem(key, '1');
          debugLog.info('LazyLoad', `🔄 Reloading page for stale chunk: ${name}`);
          window.location.reload();
        }
        throw err;
      });
  });
}

const Dashboard = lazyWithLog('Dashboard', () => import("./pages/Dashboard"));
const Index = lazyWithLog('Transcribe', () => import("./pages/Index"));
const Login = lazyWithLog('Login', () => import("./pages/Login"));
const Settings = lazyWithLog('Settings', () => import("./pages/Settings"));
const Setup = lazyWithLog('Setup', () => import("./pages/Setup"));
const TextEditor = lazyWithLog('TextEditor', () => (
  import.meta.env.DEV
    ? import(/* @vite-ignore */ `/src/pages/TextEditor.tsx?retry=${Date.now()}`)
    : import("./pages/TextEditor")
));
const Folders = lazyWithLog('Folders', () => import("./pages/Folders"));
const Benchmark = lazyWithLog('Benchmark', () => import("./pages/Benchmark"));
const Diarization = lazyWithLog('Diarization', () => import("./pages/Diarization"));
const DiarizationCompare = lazyWithLog('DiarizationCompare', () => import("./pages/DiarizationComparePage"));
const VoiceStudio = lazyWithLog('VoiceStudio', () => import("./pages/VoiceStudio"));
const AudacityLab = lazyWithLog('AudacityLab', () => import("./pages/AudacityLab"));
const NotFound = lazyWithLog('NotFound', () => import("./pages/NotFound"));
const ResetPassword = lazyWithLog('ResetPassword', () => import("./pages/ResetPassword"));
const VideoToMp3 = lazyWithLog('VideoToMp3', () => import("./pages/VideoToMp3"));
const CreationStudio = lazyWithLog('CreationStudio', () => import("./pages/CreationStudio"));
const YouTube = lazyWithLog('YouTube', () => import("./pages/YouTube"));
const AudioCleanLab = lazyWithLog('AudioCleanLab', () => import("./pages/AudioCleanLab"));
const Harmonika = lazyWithLog('Harmonika', () => import("./pages/Harmonika"));
const MeetingRecorder = lazyWithLog('MeetingRecorder', () => import("./pages/MeetingRecorder"));
const VoiceCommandAdmin = lazyWithLog('VoiceCommandAdmin', () => import("./pages/VoiceCommandAdmin"));
const SystemDashboard   = lazyWithLog('SystemDashboard',   () => import("./pages/SystemDashboard"));
const PersonalLearning = lazyWithLog('PersonalLearning', () => import("./pages/PersonalLearning"));
const Translation = lazyWithLog('Translation', () => import("./pages/Translation"));
const CompareReport     = lazyWithLog('CompareReport',     () => import("./pages/CompareReport"));
const ComparisonsHub    = lazyWithLog('ComparisonsHub',    () => import("./pages/ComparisonsHub"));
const TranscriptionLab  = lazyWithLog('TranscriptionLab',  () => import("./pages/TranscriptionLab"));
// בדיקת תמלולים בטלפון (ענן) — ההתחברות נבדקת בתוך הדף, כדי שיעבוד גם בלי חיבור
const Review            = lazyWithLog('Review',            () => import("./pages/Review"));

// Lazy non-critical UI widgets — defer past first paint
const SmartConsoleLazy = lazy(() => import("./components/SmartConsole").then(m => ({ default: m.SmartConsole })));
const TranscriptionAnalyticsLazy = lazy(() => import("./components/TranscriptionAnalytics").then(m => ({ default: m.TranscriptionAnalytics })));
const PWAInstallButtonLazy = lazy(() => import("./components/PWAInstallButton").then(m => ({ default: m.PWAInstallButton })));
const QuickCutDialogLazy = lazyWithLog('QuickCutDialog', () => import("./components/QuickCutDialog"));
const BackgroundSyncLazy = lazy(() => import("./components/BackgroundSync").then(m => ({ default: m.BackgroundSync })));
const SWUpdateNotifierLazy = lazy(() => import("./components/SWUpdateNotifier").then(m => ({ default: m.SWUpdateNotifier })));
const CloudKeySyncLazy = lazyWithLog('CloudKeySync', () => import("./components/CloudKeySync"));
const DiarizationFloatingStatusLazy = lazy(() => import("./components/DiarizationFloatingStatus").then(m => ({ default: m.DiarizationFloatingStatus })));
const LocalServerIndicatorLazy = lazy(() => import("./components/LocalServerIndicator").then(m => ({ default: m.LocalServerIndicator })));
const JobsCenterLazy = lazy(() => import("./components/jobs/JobsCenter").then(m => ({ default: m.JobsCenter })));
// העוזר החי: שיחה עם קלוד והדגמות באתר. רק באתר שרץ במחשב הזה — לשם קלוד מחובר.
const LiveAssistantPanelLazy = lazy(() => import("./components/LiveAssistantPanel").then(m => ({ default: m.LiveAssistantPanel })));
const IS_LOCAL_SITE = typeof window !== "undefined" && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
const ConversionJobsBridgeLazy = lazy(() => import("./components/jobs/ConversionJobsBridge").then(m => ({ default: m.ConversionJobsBridge })));
const TranscriptionJobsBridgeLazy = lazy(() => import("./components/jobs/TranscriptionJobsBridge").then(m => ({ default: m.TranscriptionJobsBridge })));
const RegressionWatcherLazy = lazy(() => import("./components/RegressionWatcher"));


/** Mounts children only after the browser is idle / a delay — keeps them off the critical path. */
function DeferredMount({ children, delay = 0 }: { children: React.ReactNode; delay?: number }) {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const idle = (cb: () => void) => {
      const w = window as unknown as { requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number };
      if (typeof w.requestIdleCallback === 'function') {
        w.requestIdleCallback(cb, { timeout: 1500 });
      } else {
        setTimeout(cb, 200);
      }
    };
    const t = setTimeout(() => idle(() => setShow(true)), delay);
    return () => clearTimeout(t);
  }, [delay]);
  if (!show) return null;
  return <Suspense fallback={null}>{children}</Suspense>;
}

/** Logs route changes */
const RouteLogger = () => {
  const location = useLocation();
  const prevPath = useRef(location.pathname);
  useEffect(() => {
    debugLog.info('Router', `📍 ${prevPath.current} → ${location.pathname}`);
    prevPath.current = location.pathname;
  }, [location.pathname]);
  return null;
};

const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { isAuthenticated, isLoading } = useAuth();
  useEffect(() => {
    if (isLoading) {
      debugLog.info('Auth', '🔄 ProtectedRoute: ממתין לאימות...');
    } else if (!isAuthenticated) {
      debugLog.info('Auth', '🚫 ProtectedRoute: לא מאומת → redirect /login');
    } else {
      debugLog.info('Auth', '✅ ProtectedRoute: מאומת');
    }
  }, [isLoading, isAuthenticated]);
  if (isLoading) return null;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

/** No-op loader — spinners disabled globally per user preference */
const PageLoader = ({ label = 'page' }: { label?: string }) => {
  void label;
  return null;
};


const App = () => {
  // Initialize theme on app load
  useTheme();
  const queryClient = useMemo(() => new QueryClient(), []);
  const [devFloatingButtons, setDevFloatingButtons] = useState<DevFloatingButtonsVisibility>(() => loadDevFloatingButtonsVisibility());

  useEffect(() => {
    debugLog.info('App', '📦 App component mounted');
    return () => debugLog.info('App', '📦 App component unmounted');
  }, []);

  // Prefetch likely routes after idle — eliminates spinner on first navigation.
  // Heavy pages (AudioCleanLab=rnnoise, Index=transformers) are NOT prefetched;
  // they carry large async chunks and are best loaded on-demand.
  useEffect(() => {
    const w = window as unknown as { requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number };

    // Tier 1 — tiny pages, always useful (4-8 kB each)
    const prefetchTier1 = () => {
      import("./pages/Dashboard").catch(() => {});
      import("./pages/Settings").catch(() => {});
      import("./pages/Folders").catch(() => {});
    };

    // Tier 2 — medium pages, load after Tier 1
    const prefetchTier2 = () => {
      import("./pages/Diarization").catch(() => {});
      import("./pages/MeetingRecorder").catch(() => {});
    };

    // Tier 3 — heavier pages, only load when truly idle.
    // Index is excluded because it pulls @huggingface/transformers lazily and
    // prefetching would force that 879 kB chunk to download early.
    const prefetchTier3 = () => {
      import("./pages/Benchmark").catch(() => {});
      import("./pages/VideoToMp3").catch(() => {});
      import("./pages/VoiceStudio").catch(() => {});
    };

    if (typeof w.requestIdleCallback === 'function') {
      w.requestIdleCallback(prefetchTier1, { timeout: 3000 });
      w.requestIdleCallback(prefetchTier2, { timeout: 8000 });
      w.requestIdleCallback(prefetchTier3, { timeout: 15000 });
    } else {
      setTimeout(prefetchTier1, 2000);
      setTimeout(prefetchTier2, 6000);
      setTimeout(prefetchTier3, 12000);
    }
  }, []);

  useEffect(() => {
    const handleConfigEvent = (event: Event) => {
      const customEvent = event as CustomEvent<DevFloatingButtonsVisibility>;
      if (customEvent.detail) {
        setDevFloatingButtons(customEvent.detail);
      } else {
        setDevFloatingButtons(loadDevFloatingButtonsVisibility());
      }
    };

    const handleStorage = (event: StorageEvent) => {
      if (event.key === DEV_FLOATING_BUTTONS_STORAGE_KEY) {
        setDevFloatingButtons(loadDevFloatingButtonsVisibility());
      }
    };

    window.addEventListener(DEV_FLOATING_BUTTONS_EVENT, handleConfigEvent as EventListener);
    window.addEventListener("storage", handleStorage);
    return () => {
      window.removeEventListener(DEV_FLOATING_BUTTONS_EVENT, handleConfigEvent as EventListener);
      window.removeEventListener("storage", handleStorage);
    };
  }, []);

  return (
  <ErrorBoundary>
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <CloudPreferencesProvider>
      <DesignModeProvider>
      <TooltipProvider>
        <DesignModeOverlay />
        <Toaster />
        <Sonner />
        {/* גרסה 7: מעבר רך ונתיבים יחסיים הם ברירת המחדל, והדגלים כבר אינם קיימים */}
        <BrowserRouter>
          <DiarizationQueueProvider>
          <PageMarker />
          <RouteLogger />
          <TouchHoverReveal />
          <ThemeShortcutListener />
          <DeferredMount delay={0}><CloudKeySyncLazy /></DeferredMount>
          <DeferredMount delay={500}><BackgroundSyncLazy /></DeferredMount>
          <DeferredMount delay={1000}><SWUpdateNotifierLazy /></DeferredMount>
          {devFloatingButtons.smartConsole && <DeferredMount delay={1500}><SmartConsoleLazy /></DeferredMount>}
          {devFloatingButtons.transcriptionAnalytics && <DeferredMount delay={1500}><TranscriptionAnalyticsLazy /></DeferredMount>}
          {devFloatingButtons.pwaInstall && <DeferredMount delay={2000}><PWAInstallButtonLazy /></DeferredMount>}
          {devFloatingButtons.diarizationStatus && <DeferredMount delay={500}><DiarizationFloatingStatusLazy /></DeferredMount>}
          <DeferredMount delay={1800}><LocalServerIndicatorLazy /></DeferredMount>
          <DeferredMount delay={800}><JobsCenterLazy /></DeferredMount>
          {IS_LOCAL_SITE && <DeferredMount delay={1000}><LiveAssistantPanelLazy /></DeferredMount>}
          <DeferredMount delay={1200}><ConversionJobsBridgeLazy /></DeferredMount>
          <DeferredMount delay={1400}><TranscriptionJobsBridgeLazy /></DeferredMount>
          <DeferredMount delay={1600}><RegressionWatcherLazy /></DeferredMount>
          
          <AppSidebar />
          <DeferredMount delay={200}><QuickCutDialogLazy /></DeferredMount>
          <AppLayout>
            <Suspense fallback={<PageLoader label="suspense" />}>
              <Routes>
                <Route path="/" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
                <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
                <Route path="/transcribe" element={<ProtectedRoute><Index /></ProtectedRoute>} />
                <Route path="/youtube" element={<ProtectedRoute><YouTube /></ProtectedRoute>} />
                <Route path="/login" element={<Login />} />
                <Route path="/reset-password" element={<ResetPassword />} />
                <Route path="/settings" element={<ProtectedRoute><Settings /></ProtectedRoute>} />
                <Route path="/setup" element={<ProtectedRoute><Setup /></ProtectedRoute>} />
                <Route path="/text-editor" element={<ProtectedRoute><TextEditor /></ProtectedRoute>} />
                <Route path="/folders" element={<ProtectedRoute><Folders /></ProtectedRoute>} />
                <Route path="/benchmark" element={<Navigate to="/compare?tab=enhance" replace />} />
                <Route path="/voice-studio" element={<ProtectedRoute><VoiceStudio /></ProtectedRoute>} />
                <Route path="/audacity-lab" element={<ProtectedRoute><AudacityLab /></ProtectedRoute>} />
                <Route path="/creation-studio" element={<ProtectedRoute><CreationStudio /></ProtectedRoute>} />
                <Route path="/diarization" element={<ProtectedRoute><Diarization /></ProtectedRoute>} />
                <Route path="/compare" element={<ProtectedRoute><ComparisonsHub /></ProtectedRoute>} />
                <Route path="/diarization/compare" element={<RedirectKeepingState to="/compare?tab=diarization" />} />
                <Route path="/compare-report" element={<Navigate to="/compare?tab=transcripts" replace />} />
                <Route path="/video-to-mp3" element={<ProtectedRoute><VideoToMp3 /></ProtectedRoute>} />
                <Route path="/audio-clean" element={<ProtectedRoute><AudioCleanLab /></ProtectedRoute>} />
                <Route path="/harmonika" element={<ProtectedRoute><Harmonika /></ProtectedRoute>} />
                <Route path="/meeting-recorder" element={<ProtectedRoute><MeetingRecorder /></ProtectedRoute>} />
                <Route path="/voice-command-admin" element={<ProtectedRoute><VoiceCommandAdmin /></ProtectedRoute>} />
                <Route path="/system-dashboard" element={<ProtectedRoute><SystemDashboard /></ProtectedRoute>} />
                <Route path="/transcription-lab" element={<ProtectedRoute><TranscriptionLab /></ProtectedRoute>} />
                <Route path="/lashon-kodesh" element={<Navigate to="/transcription-lab?mode=lashon-kodesh" replace />} />
                <Route path="/loshon-kodesh-rules" element={<Navigate to="/personal-learning?tab=loshon-kodesh" replace />} />
                <Route path="/personal-learning" element={<ProtectedRoute><PersonalLearning /></ProtectedRoute>} />
                <Route path="/translation" element={<ProtectedRoute><Translation /></ProtectedRoute>} />
                <Route path="/review" element={<Review />} />
                <Route path="/asr-training" element={<Navigate to="/transcription-lab" replace />} />
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </AppLayout>
          </DiarizationQueueProvider>
        </BrowserRouter>
      </TooltipProvider>
      </DesignModeProvider>
      </CloudPreferencesProvider>
    </AuthProvider>
  </QueryClientProvider>
  </ErrorBoundary>
  );
};

export default App;
