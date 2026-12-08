import { useState, useEffect, useRef, useCallback, useMemo } from "react";
import { useCloudPreferences } from "@/hooks/useCloudPreferences";
import { useCloudFolders } from "@/hooks/useCloudFolders";
import { useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import {
  LayoutDashboard,
  Mic,
  FileText,
  Settings,
  LogIn,
  LogOut,
  Pin,
  PinOff,
  User,
  ChevronLeft,
  Folder,
  FolderPlus,
  FolderOpen,
  ChevronDown,
  Plus,
  Trash2,
  Server,
  BarChart3,
  Music,
  Menu,
  Users,
  GitCompareArrows,
  Waves,
  SlidersHorizontal,
  Clapperboard,
  Wand2,
  AudioLines,
  Video,
  Youtube,
  Bot,
  Languages,
  FlaskConical,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useTestingCenterLink } from "@/hooks/useTestingCenterLink";
import { usePhoneQuizLink } from "@/hooks/usePhoneQuizLink";
import { ClipboardCheck, ExternalLink, Smartphone, Headphones } from "lucide-react";
import { Separator } from "@/components/ui/separator";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Input } from "@/components/ui/input";
import { toast } from "@/hooks/use-toast";
import { useIsMobile } from "@/hooks/use-mobile";
import { ThemeQuickPicker } from "@/components/ThemeQuickPicker";

const SIDEBAR_WIDTH = 260;
const TRIGGER_ZONE = 16;
const EDGE_SWIPE_ZONE = 28;
const SWIPE_THRESHOLD = 44;
const SWIPE_MAX_VERTICAL_DRIFT = 34;

interface NavItem {
  label: string;
  icon: React.ElementType;
  path: string;
}

const navItems: NavItem[] = [
  { label: "דשבורד", icon: LayoutDashboard, path: "/" },
  { label: "תמלול", icon: Mic, path: "/transcribe" },
  { label: "תמלול מ-YouTube", icon: Youtube, path: "/youtube" },
  { label: "מקליט פגישות", icon: Video, path: "/meeting-recorder" },
  { label: "סטודיו קול", icon: Waves, path: "/voice-studio" },
  { label: "אודסיטי לאב", icon: SlidersHorizontal, path: "/audacity-lab" },
  { label: "סטודיו יצירה", icon: Clapperboard, path: "/creation-studio" },
  { label: "ניקוי קול", icon: Wand2, path: "/audio-clean" },
  { label: "תיקיות", icon: FolderOpen, path: "/folders" },
  { label: "עורך טקסט", icon: FileText, path: "/text-editor" },
  { label: "תרגום", icon: Languages, path: "/translation" },
  { label: "מעבדת תמלול", icon: FlaskConical, path: "/transcription-lab" },
  // בדיקת הטקסט הנכון של הקלטות המבחן מהטלפון — דרך הענן, עובד גם כשהמחשב כבוי (08.12.2026)
  { label: "בדיקת תמלולים", icon: Headphones, path: "/review" },
  { label: "זיהוי דוברים", icon: Users, path: "/diarization" },
  { label: "השוואות", icon: GitCompareArrows, path: "/compare" },
  { label: "מרכז אודיו וחיתוך", icon: Music, path: "/video-to-mp3" },
  { label: "הרמוניקיה", icon: AudioLines, path: "/harmonika" },
  { label: "התקנת שרת", icon: Server, path: "/setup" },
  { label: "לוח בקרה", icon: Bot, path: "/system-dashboard" },
  { label: "הגדרות", icon: Settings, path: "/settings" },
];

export const useSidebarPinned = () => {
  const { preferences } = useCloudPreferences();
  return preferences.sidebar_pinned;
};

/** Local (non-cloud) folder management via localStorage */
const LOCAL_FOLDERS_KEY = 'local_folders';
const getLocalFolders = (): string[] => {
  try { return JSON.parse(localStorage.getItem(LOCAL_FOLDERS_KEY) || '[]'); } catch { return []; }
};
const saveLocalFolders = (folders: string[]) => {
  localStorage.setItem(LOCAL_FOLDERS_KEY, JSON.stringify(folders));
};

const AppSidebar = () => {
  const { isAuthenticated, user, logout, isLoading, isAdmin } = useAuth();
  const { folders: cloudFolders } = useCloudFolders();
  const navigate = useNavigate();
  const testingCenterLink = useTestingCenterLink();
  const phoneQuizLink = usePhoneQuizLink();
  const location = useLocation();
  const sidebarRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLDivElement>(null);
  const closeTimerRef = useRef<ReturnType<typeof setTimeout>>();
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const isMobile = useIsMobile();

  const [isOpen, setIsOpen] = useState(false);
  const [foldersOpen, setFoldersOpen] = useState(true);
  const [showNewFolder, setShowNewFolder] = useState(false);
  const [newFolderName, setNewFolderName] = useState("");
  const [localFolders, setLocalFolders] = useState<string[]>(getLocalFolders);

  // Merge cloud and local folders
  const folders = useMemo(() => {
    if (isAuthenticated) return cloudFolders;
    return localFolders.map(name => ({ name, count: 0 }));
  }, [isAuthenticated, cloudFolders, localFolders]);

  const addLocalFolder = (name: string) => {
    const trimmed = name.trim();
    if (!trimmed) return;
    const updated = [...new Set([...localFolders, trimmed])];
    setLocalFolders(updated);
    saveLocalFolders(updated);
  };

  const removeLocalFolder = (name: string) => {
    const updated = localFolders.filter(f => f !== name);
    setLocalFolders(updated);
    saveLocalFolders(updated);
  };
  const { preferences, updatePreference } = useCloudPreferences();
  const [isPinnedPreference, setIsPinned] = useState(preferences.sidebar_pinned);
  const lastPinnedRef = useRef(preferences.sidebar_pinned);

  useEffect(() => {
    if (preferences.sidebar_pinned !== isPinnedPreference) {
      setIsPinned(preferences.sidebar_pinned);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preferences.sidebar_pinned]);

  useEffect(() => {
    if (lastPinnedRef.current === isPinnedPreference) return;
    lastPinnedRef.current = isPinnedPreference;
    if (isPinnedPreference !== preferences.sidebar_pinned) {
      updatePreference('sidebar_pinned', isPinnedPreference);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isPinnedPreference]);

  // Pinning is a desktop preference. On mobile the sidebar is always an
  // off-canvas overlay and must never reserve horizontal page space.
  const isPinned = isPinnedPreference && !isMobile;

  useEffect(() => {
    window.dispatchEvent(new CustomEvent("sidebar-pin-change", { detail: isPinned }));
  }, [isPinned]);

  useEffect(() => {
    if (isPinned) setIsOpen(true);
    else if (isMobile) setIsOpen(false);
  }, [isMobile, isPinned]);

  // Notify AppLayout when sidebar visibility changes
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("sidebar-open-change", { detail: isOpen }));
  }, [isOpen]);

  // Track latest isOpen in a ref so touch listeners don't need to re-attach on every change.
  const isOpenRef = useRef(isOpen);
  useEffect(() => {
    isOpenRef.current = isOpen;
  }, [isOpen]);

  useEffect(() => {
    if (!isMobile || isPinned) return;

    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length !== 1) {
        touchStartRef.current = null;
        return;
      }
      const touch = e.touches[0];
      if (isOpenRef.current) {
        touchStartRef.current = { x: touch.clientX, y: touch.clientY };
      } else if (touch.clientX >= window.innerWidth - EDGE_SWIPE_ZONE) {
        touchStartRef.current = { x: touch.clientX, y: touch.clientY };
      } else {
        touchStartRef.current = null;
      }
    };

    const onTouchMove = (e: TouchEvent) => {
      const start = touchStartRef.current;
      if (!start || e.touches.length !== 1) return;
      const touch = e.touches[0];
      const rawDx = touch.clientX - start.x; // positive = moved right
      const adx = Math.abs(rawDx);
      const dy = Math.abs(touch.clientY - start.y);

      // Cancel if clearly a vertical scroll
      if (dy > SWIPE_MAX_VERTICAL_DRIFT && dy > adx) {
        touchStartRef.current = null;
        return;
      }

      if (isOpenRef.current) {
        // Close (RTL): swipe left→right
        if (rawDx > SWIPE_THRESHOLD && dy <= SWIPE_MAX_VERTICAL_DRIFT) {
          setIsOpen(false);
          touchStartRef.current = null;
        }
      } else {
        // Open (RTL): swipe right→left from right edge
        if (-rawDx > SWIPE_THRESHOLD && dy <= SWIPE_MAX_VERTICAL_DRIFT) {
          setIsOpen(true);
          touchStartRef.current = null;
        }
      }
    };

    const onTouchEnd = () => {
      touchStartRef.current = null;
    };

    window.addEventListener("touchstart", onTouchStart, { passive: true });
    window.addEventListener("touchmove", onTouchMove, { passive: true });
    window.addEventListener("touchend", onTouchEnd, { passive: true });
    window.addEventListener("touchcancel", onTouchEnd, { passive: true });

    return () => {
      window.removeEventListener("touchstart", onTouchStart);
      window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("touchend", onTouchEnd);
      window.removeEventListener("touchcancel", onTouchEnd);
    };
  }, [isMobile, isPinned]);



  const handleMouseEnterTrigger = useCallback(() => {
    clearTimeout(closeTimerRef.current);
    setIsOpen(true);
  }, []);

  const handleMouseEnterSidebar = useCallback(() => {
    clearTimeout(closeTimerRef.current);
  }, []);

  const handleMouseLeaveSidebar = useCallback(() => {
    if (isPinned) return;
    closeTimerRef.current = setTimeout(() => setIsOpen(false), 300);
  }, [isPinned]);

  const handleMouseLeaveTrigger = useCallback(() => {
    if (isPinned) return;
    closeTimerRef.current = setTimeout(() => setIsOpen(false), 300);
  }, [isPinned]);

  const displayName =
    user?.user_metadata?.full_name ||
    user?.user_metadata?.name ||
    user?.email?.split("@")[0] ||
    "";

  const isActive = (path: string) => location.pathname === path;

  return (
    <>
      {isMobile && !isOpen && (
        <button
          onClick={() => setIsOpen(true)}
          className="fixed z-[61] flex h-7 w-7 items-center justify-center bg-transparent p-0 text-foreground/75 transition-colors hover:text-foreground active:text-foreground"
          style={{
            top: "calc(max(env(safe-area-inset-top), 0px) + 0.25rem)",
            right: "0.35rem",
          }}
          aria-label="פתח תפריט"
        >
          <Menu className="h-3.5 w-3.5" />
        </button>
      )}

      {/* Trigger zone - invisible strip on the right edge (desktop only) */}
      {!isPinned && !isMobile && (
        <div
          ref={triggerRef}
          className="fixed top-0 right-0 h-full z-[60]"
          style={{ width: TRIGGER_ZONE }}
          onMouseEnter={handleMouseEnterTrigger}
          onMouseLeave={handleMouseLeaveTrigger}
        />
      )}

      {/* Overlay when open and not pinned — transparent click-catcher, no visual blocking */}
      {isOpen && !isPinned && (
        <div
          className={cn(
            "fixed inset-0 z-[59] transition-opacity duration-300",
            isMobile && "bg-black/40"
          )}
          onClick={() => setIsOpen(false)}
        />
      )}

      {/* Sidebar */}
      <div
        ref={sidebarRef}
        dir="rtl"
        className={cn(
          "fixed top-0 right-0 h-full z-[60] flex flex-col",
          "bg-card border-l border-border shadow-xl",
          "transition-transform duration-300 ease-in-out",
          isOpen ? "translate-x-0" : "translate-x-full"
        )}
        style={{ width: SIDEBAR_WIDTH }}
        onMouseEnter={handleMouseEnterSidebar}
        onMouseLeave={handleMouseLeaveSidebar}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-4" dir="rtl">
          <h2 className="text-base font-bold text-foreground tracking-tight text-right">
            ניווט
          </h2>
          <div className="flex items-center gap-1">
            <ThemeQuickPicker
              onManage={() => {
                navigate('/settings#themes-section');
                if (!isPinned) setIsOpen(false);
              }}
            />
            {!isMobile && (
              <button
                onClick={() => setIsPinned((p) => !p)}
                className={cn(
                  "p-1.5 rounded-md transition-colors",
                  isPinned
                    ? "text-primary bg-primary/10"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted"
                )}
                title={isPinned ? "שחרר" : "הצמד"}
              >
                {isPinned ? <Pin className="w-4 h-4" /> : <PinOff className="w-4 h-4" />}
              </button>
            )}
            {!isPinned && (
              <button
                onClick={() => setIsOpen(false)}
                className="p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
                title="סגור תפריט"
                aria-label="סגור תפריט"
              >
                <ChevronLeft className="w-4 h-4 rotate-180" />
              </button>
            )}
          </div>
        </div>

        <Separator />

        {/* Nav items */}
        <ScrollArea className="flex-1 py-2">
          <nav className="flex flex-col gap-1 px-3" dir="rtl">
            {navItems.map((item) => (
              <button
                key={item.path}
                onClick={() => {
                  navigate(item.path);
                  if (!isPinned) setIsOpen(false);
                }}
                className={cn(
                  "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors w-full",
                  isActive(item.path)
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted"
                )}
              >
                <item.icon className="w-5 h-5 shrink-0 text-blue-900" />
                <span className="flex-1 text-right">{item.label}</span>
              </button>
            ))}

            {/* מרכז הבדיקות: רק כשהשרת שבמחשב פועל (הנתונים נשארים במחשב; האתר רק מקשר) */}
            {testingCenterLink && (
              <a
                href={testingCenterLink}
                target="_blank"
                rel="noopener noreferrer"
                data-testid="testing-center-link"
                title="המבחנים, ההשוואות ומעבדת ההנחיות — רצים בשרת שבמחשב שלך"
                onClick={() => { if (!isPinned) setIsOpen(false); }}
                className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors w-full text-muted-foreground hover:text-foreground hover:bg-muted"
              >
                <ClipboardCheck className="w-5 h-5 shrink-0 text-blue-900" />
                <span className="flex-1 text-right">מרכז הבדיקות</span>
                <ExternalLink className="w-3.5 h-3.5 shrink-0 opacity-60" />
              </a>
            )}

            {/* בדיקה בטלפון: רק כשהאתר נפתח מהרשת הפרטית — שאלה אחת בכל פעם, והתשובות נשמרות במחשב */}
            {phoneQuizLink && (
              <a
                href={phoneQuizLink}
                data-testid="phone-quiz-link"
                title="בדיקת הטקסט הנכון של הקלטות המבחן: שומעים ובוחרים מה נאמר"
                onClick={() => { if (!isPinned) setIsOpen(false); }}
                className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors w-full text-muted-foreground hover:text-foreground hover:bg-muted"
              >
                <Smartphone className="w-5 h-5 shrink-0 text-blue-900" />
                <span className="flex-1 text-right">בדיקה בטלפון</span>
              </a>
            )}

            {/* Admin-only: Voice Command */}
            {isAdmin && (
              <button
                onClick={() => {
                  navigate("/voice-command-admin");
                  if (!isPinned) setIsOpen(false);
                }}
                className={cn(
                  "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors w-full border",
                  isActive("/voice-command-admin")
                    ? "bg-purple-700 text-white border-purple-600 shadow-sm"
                    : "text-muted-foreground border-border hover:text-foreground hover:bg-muted"
                )}
              >
                <Bot className="w-5 h-5 shrink-0" />
                <span className="flex-1 text-right">פקודות קוליות</span>
                <span className="text-[0.58rem] px-1.5 py-0.5 rounded bg-purple-900 text-purple-300 border border-purple-700">מנהל</span>
              </button>
            )}
          </nav>

          {/* Folders section - always visible */}
          <Separator className="my-2" />
          <div className="px-3" dir="rtl">
            <div className="flex items-center justify-between">
              <button
                onClick={() => {
                  navigate('/folders');
                  if (!isPinned) setIsOpen(false);
                }}
                className={cn(
                  "flex items-center gap-2 px-3 py-2 text-sm font-bold rounded-lg transition-colors",
                  isActive('/folders')
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-foreground hover:bg-muted"
                )}
              >
                <FolderOpen className="w-4 h-4" />
                <span className="text-right">תיקיות</span>
                {folders.length > 0 && (
                  <span className={cn("text-[10px] rounded-full px-1.5 py-0.5", isActive('/folders') ? "bg-primary-foreground/20 text-primary-foreground" : "text-muted-foreground bg-muted")}>{folders.length}</span>
                )}
              </button>
              <div className="flex items-center gap-0.5">
                <button
                  onClick={() => setFoldersOpen(p => !p)}
                  className="p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
                  title={foldersOpen ? "סגור רשימה" : "פתח רשימה"}
                >
                  <ChevronDown className={cn("w-4 h-4 transition-transform", foldersOpen && "rotate-180")} />
                </button>
                <button
                  onClick={() => setShowNewFolder(true)}
                  className="p-1.5 rounded-md text-muted-foreground hover:text-primary hover:bg-primary/10 transition-colors"
                  title="תיקיה חדשה"
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
            </div>

            {foldersOpen && (
              <div className="flex flex-col gap-0.5 mt-1">
                {/* All transcripts */}
                <button
                  onClick={() => {
                    navigate('/transcribe');
                    if (!isPinned) setIsOpen(false);
                  }}
                  className={cn(
                    "flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-medium transition-colors w-full text-right",
                    location.pathname === '/transcribe' && !new URLSearchParams(location.search).get('folder')
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted"
                  )}
                >
                  <FolderOpen className="w-3.5 h-3.5 shrink-0" />
                  <span>הכל</span>
                </button>

                {/* Folder list */}
                {folders.map(f => {
                  const isActiveFolder = location.pathname === '/transcribe' &&
                    new URLSearchParams(location.search).get('folder') === f.name;
                  return (
                    <div
                      key={f.name}
                      className={cn(
                        "flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-medium transition-colors w-full text-right group",
                        isActiveFolder
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:text-foreground hover:bg-muted"
                      )}
                    >
                      <button
                        className="flex items-center gap-2 flex-1 min-w-0 text-right"
                        onClick={() => {
                          navigate(`/transcribe?folder=${encodeURIComponent(f.name)}`);
                          if (!isPinned) setIsOpen(false);
                        }}
                        title={f.name}
                      >
                        <Folder className="w-3.5 h-3.5 shrink-0" />
                        <span className="truncate flex-1">{f.name}</span>
                        {f.count > 0 && <span className="text-[10px] opacity-60">{f.count}</span>}
                      </button>
                      {!isAuthenticated && (
                        <button
                          onClick={() => {
                            removeLocalFolder(f.name);
                            toast({ title: "תיקיה נמחקה", description: f.name });
                          }}
                          className="opacity-0 group-hover:opacity-100 p-0.5 rounded hover:text-destructive transition-all"
                          title="מחק תיקיה"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  );
                })}

                {folders.length === 0 && !showNewFolder && (
                  <p className="text-[11px] text-muted-foreground px-3 py-1 text-right">אין תיקיות עדיין — לחץ + להוספה</p>
                )}

                {/* Create new folder */}
                {showNewFolder && (
                  <div className="flex gap-1 px-2 mt-1">
                    <Input
                      placeholder="שם תיקיה..."
                      value={newFolderName}
                      onChange={(e) => setNewFolderName(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && newFolderName.trim()) {
                          if (!isAuthenticated) addLocalFolder(newFolderName.trim());
                          navigate(`/transcribe?folder=${encodeURIComponent(newFolderName.trim())}`);
                          setShowNewFolder(false);
                          setNewFolderName("");
                          if (!isPinned) setIsOpen(false);
                        }
                        if (e.key === 'Escape') {
                          setShowNewFolder(false);
                          setNewFolderName("");
                        }
                      }}
                      className="text-xs h-7"
                      dir="rtl"
                      autoFocus
                    />
                  </div>
                )}
              </div>
            )}
          </div>
        </ScrollArea>

        <Separator />

        {/* Footer - user info */}
        <div className="px-3 py-3" dir="rtl">
          {isLoading ? null : isAuthenticated ? (
            <div className="flex items-center gap-3 px-2">
              <div className="w-8 h-8 rounded-full bg-primary/10 flex items-center justify-center shrink-0">
                <User className="w-4 h-4 text-blue-900" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-foreground truncate text-right inline-flex items-center gap-1.5">
                  {displayName}
                  {isAdmin && (
                    <span
                      className="inline-flex items-center justify-center rounded-full bg-amber-500/20 text-amber-700 border border-amber-600/40 text-[10px] font-bold leading-none w-4 h-4"
                      title="Admin"
                      aria-label="Admin"
                    >
                      A
                    </span>
                  )}
                </p>
              </div>
              <button
                onClick={async () => {
                  await logout();
                  navigate("/login");
                }}
                className="p-1.5 rounded-md text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
                title="התנתק"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <button
              onClick={() => {
                navigate("/login");
                if (!isPinned) setIsOpen(false);
              }}
              className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-primary hover:bg-primary/10 transition-colors w-full"
            >
              <LogIn className="w-5 h-5 text-blue-900" />
              <span>התחבר</span>
            </button>
          )}
        </div>
      </div>
    </>
  );
};

export default AppSidebar;
