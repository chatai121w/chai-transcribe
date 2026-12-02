import { useState, useEffect, useMemo, useRef } from "react";
import {
  CIRCLE_SIZE, avoidOverlap, clampToViewport, defaultCirclePosition, isDrag, normalizeFloatingState, parseSavedPosition,
  type FloatingState, type Point, type Size,
} from "@/lib/floatingWidget";
import { readLocalJobsCenterVisible } from "@/lib/jobsCenterPrefs";
import { useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useTranscriptionJobs } from "@/hooks/useTranscriptionJobs";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Loader2, CheckCircle2, XCircle, RefreshCw, Trash2, FileText,
  Clock, ChevronDown, ListChecks, SlidersHorizontal, ArrowUpDown
} from "lucide-react";

const statusConfig: Record<string, { label: string; icon: React.ElementType; className: string }> = {
  uploading:  { label: "מעלה...",  icon: Loader2, className: "text-primary" },
  pending:    { label: "ממתין",    icon: Clock, className: "text-yellow-500" },
  processing: { label: "מעבד...",  icon: Loader2, className: "text-primary" },
  completed:  { label: "הושלם",    icon: CheckCircle2, className: "text-green-500" },
  failed:     { label: "נכשל",     icon: XCircle, className: "text-destructive" },
};

const STORAGE_KEY = "global-jobs-widget-state";
const STORAGE_POS_KEY = "global-jobs-widget-position";

/** המקום השמור של כפתור מרכז המשימות, כדי לא לכסות אותו. */
function readJobsCenterButton(): (Point & Size) | null {
  if (!readLocalJobsCenterVisible()) return null;
  try {
    const { left, top } = JSON.parse(localStorage.getItem("jobsCenter.button.pos") || "null") ?? {};
    return Number.isFinite(left) && Number.isFinite(top) ? { x: left, y: top, width: 40, height: 40 } : null;
  } catch { return null; }
}
const CIRCLE = { width: CIRCLE_SIZE, height: CIRCLE_SIZE };
const currentViewport = (): Size => ({ width: window.innerWidth, height: window.innerHeight });
const STORAGE_SIZE_KEY = "global-jobs-widget-size";

const MIN_WIDTH = 300;
const MAX_WIDTH = 760;
const MIN_HEIGHT = 220;
const MAX_HEIGHT = 680;

// שני מצבים בלבד: פתוחה, או עיגול. ה"שורה" שנשארה אחרי מזעור בוטלה (היא כיסתה את התוכן).
type WidgetState = FloatingState;
type JobsViewMode = "comfortable" | "compact" | "filename" | "multiline";
type JobsSortMode = "newest" | "oldest" | "status" | "name";

export const GlobalJobsWidget = () => {
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { jobs, retryJob, deleteJob } = useTranscriptionJobs();

  const [state, setState] = useState<WidgetState>(() => {
    try {
      return normalizeFloatingState(localStorage.getItem(STORAGE_KEY));
    } catch {
      return "expanded";
    }
  });
  const [viewMode, setViewMode] = useState<JobsViewMode>(() => {
    try {
      return (localStorage.getItem("global-jobs-widget-view") as JobsViewMode) || "comfortable";
    } catch {
      return "comfortable";
    }
  });
  const [sortMode, setSortMode] = useState<JobsSortMode>(() => {
    try {
      return (localStorage.getItem("global-jobs-widget-sort") as JobsSortMode) || "newest";
    } catch {
      return "newest";
    }
  });
  const [searchQuery, setSearchQuery] = useState("");

  const [size, setSize] = useState<{ width: number; height: number }>(() => {
    try {
      const saved = localStorage.getItem(STORAGE_SIZE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as { width?: number; height?: number };
        if (typeof parsed.width === "number" && typeof parsed.height === "number") {
          return {
            width: Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, parsed.width)),
            height: Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, parsed.height)),
          };
        }
      }
    } catch {
      // noop
    }
    return { width: 360, height: 420 };
  });

  // המיקום של החלונית במסך. היא צפה: אפשר לגרור אותה לכל מקום, והמיקום נשמר.
  const [pos, setPos] = useState<Point>(() => {
    if (typeof window === "undefined") return { x: 16, y: 120 };
    let saved: Point | null = null;
    try { saved = parseSavedPosition(localStorage.getItem(STORAGE_POS_KEY)); } catch { /* noop */ }
    return saved ?? defaultCirclePosition(currentViewport());
  });
  const moveRef = useRef<{ start: Point; origin: Point; moved: boolean } | null>(null);
  // גרירה מסתיימת באירוע לחיצה; הדגל מונע ממנה לפתוח את החלונית בטעות
  const draggedRef = useRef(false);

  const beginMove = (event: React.PointerEvent, origin: Point) => {
    if (event.button !== 0) return;
    moveRef.current = { start: { x: event.clientX, y: event.clientY }, origin, moved: false };
    draggedRef.current = false;
    (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
  };
  const continueMove = (event: React.PointerEvent, itemSize: Size) => {
    const move = moveRef.current;
    if (!move) return;
    const current = { x: event.clientX, y: event.clientY };
    if (!move.moved && !isDrag(move.start, current)) return;
    move.moved = true;
    draggedRef.current = true;
    setPos(clampToViewport(
      { x: move.origin.x + current.x - move.start.x, y: move.origin.y + current.y - move.start.y },
      itemSize, currentViewport(),
    ));
  };
  const endMove = (event: React.PointerEvent) => {
    moveRef.current = null;
    (event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId);
  };
  const dragRef = useRef<{
    dir: string;
    startX: number;
    startY: number;
    startWidth: number;
    startHeight: number;
  } | null>(null);

  const clampSize = (width: number, height: number) => {
    const viewportWidth = typeof window !== "undefined" ? window.innerWidth : MAX_WIDTH;
    const viewportHeight = typeof window !== "undefined" ? window.innerHeight : MAX_HEIGHT;

    const maxWidthByViewport = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, viewportWidth - 32));
    const maxHeightByViewport = Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, viewportHeight - 32));

    return {
      width: Math.max(MIN_WIDTH, Math.min(maxWidthByViewport, width)),
      height: Math.max(MIN_HEIGHT, Math.min(maxHeightByViewport, height)),
    };
  };

  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, state); } catch { /* noop */ }
  }, [state]);

  useEffect(() => {
    try { localStorage.setItem("global-jobs-widget-view", viewMode); } catch { /* noop */ }
  }, [viewMode]);

  useEffect(() => {
    try { localStorage.setItem("global-jobs-widget-sort", sortMode); } catch { /* noop */ }
  }, [sortMode]);

  useEffect(() => {
    try { localStorage.setItem(STORAGE_SIZE_KEY, JSON.stringify(size)); } catch { /* noop */ }
  }, [size]);

  useEffect(() => {
    try { localStorage.setItem(STORAGE_POS_KEY, JSON.stringify(pos)); } catch { /* noop */ }
  }, [pos]);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const onResize = () => {
      setSize((prev) => clampSize(prev.width, prev.height));
      setPos((prev) => clampToViewport(prev, CIRCLE, currentViewport()));
    };

    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const onMove = (event: MouseEvent) => {
      const drag = dragRef.current;
      if (!drag) return;

      const dx = event.clientX - drag.startX;
      const dy = event.clientY - drag.startY;

      let nextWidth = drag.startWidth;
      let nextHeight = drag.startHeight;

      if (drag.dir.includes("e")) nextWidth = drag.startWidth + dx;
      if (drag.dir.includes("w")) nextWidth = drag.startWidth - dx;
      if (drag.dir.includes("s")) nextHeight = drag.startHeight + dy;
      if (drag.dir.includes("n")) nextHeight = drag.startHeight - dy;

      setSize(clampSize(nextWidth, nextHeight));
    };

    const onUp = () => {
      dragRef.current = null;
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };

    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, []);

  const startResize = (dir: string, cursor: string, event: React.MouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.stopPropagation();
    dragRef.current = {
      dir,
      startX: event.clientX,
      startY: event.clientY,
      startWidth: size.width,
      startHeight: size.height,
    };
    document.body.style.userSelect = "none";
    document.body.style.cursor = cursor;
  };

  const bodyHeight = useMemo(() => Math.max(130, size.height - 96), [size.height]);

  // כשהחלונית ממוזערת, העיגול מציג את מספר התמלולים הפעילים; אין צורך לפתוח אותה לבד
  const activeCount = jobs.filter(j => ['pending', 'uploading', 'processing'].includes(j.status)).length;

  // Hide on the main /transcribe page (full panel already shown there) and on auth/login
  const isHiddenRoute = location.pathname === "/transcribe" || location.pathname === "/login" || location.pathname === "/reset-password";

  const visibleJobs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const filtered = q
      ? jobs.filter((job) => (job.file_name || "קובץ אודיו").toLowerCase().includes(q))
      : jobs;

    const statusRank: Record<string, number> = {
      uploading: 0,
      processing: 1,
      pending: 2,
      failed: 3,
      completed: 4,
    };

    const sorted = [...filtered].sort((a, b) => {
      if (sortMode === "name") {
        return (a.file_name || "").localeCompare(b.file_name || "", "he");
      }
      if (sortMode === "oldest") {
        return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
      }
      if (sortMode === "status") {
        const rankDiff = (statusRank[a.status] ?? 99) - (statusRank[b.status] ?? 99);
        if (rankDiff !== 0) return rankDiff;
        return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      }
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    });

    return sorted.slice(0, 10);
  }, [jobs, searchQuery, sortMode]);

  if (!user || jobs.length === 0 || isHiddenRoute) return null;

  const formatTime = (dateStr: string) => {
    const d = new Date(dateStr);
    return d.toLocaleString('he-IL', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' });
  };


  // ממוזערת: עיגול בלבד, בלי שורה. לחיצה פותחת, גרירה מזיזה.
  if (state === "minimized") {
    // שני הכפתורים הצפים נגררים ונשמרים בנפרד, ויכלו להיגרר זה על זה
    const circle = avoidOverlap(clampToViewport(pos, CIRCLE, currentViewport()), CIRCLE, readJobsCenterButton(), currentViewport());
    return (
      <button
        type="button"
        data-testid="jobs-widget-circle"
        onPointerDown={(event) => beginMove(event, circle)}
        onPointerMove={(event) => continueMove(event, CIRCLE)}
        onPointerUp={endMove}
        onClick={() => {
          if (draggedRef.current) { draggedRef.current = false; return; }
          setState("expanded");
        }}
        className="fixed z-40 flex touch-none cursor-grab items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg transition-colors hover:bg-primary/90 active:cursor-grabbing"
        style={{ left: `${circle.x}px`, top: `${circle.y}px`, width: `${CIRCLE_SIZE}px`, height: `${CIRCLE_SIZE}px` }}
        dir="rtl"
        title="תמלולים בתהליך — לחיצה פותחת, גרירה מזיזה"
        aria-label={activeCount > 0 ? `תמלולים בתהליך, ${activeCount} פעילים` : "תמלולים בתהליך"}
      >
        <ListChecks className="h-5 w-5" />
        {activeCount > 0 && (
          <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
            {activeCount}
          </span>
        )}
      </button>
    );
  }

  // פתוחה: צפה במקום שבו נגררה, ומוזזת רק כמה שצריך כדי להיכנס כולה למסך
  const panelSize = { width: size.width, height: size.height };
  const panelPos = clampToViewport(pos, panelSize, currentViewport());

  return (
    <Card
      dir="rtl"
      data-testid="jobs-widget-panel"
      className="fixed z-40 shadow-2xl border-primary/20 overflow-hidden"
      style={{
        width: `${size.width}px`,
        maxWidth: "calc(100vw - 1rem)",
        left: `${panelPos.x}px`,
        top: `${panelPos.y}px`,
      }}
    >
      {/* Resize handles */}
      {state === "expanded" && (
        <>
          <div className="absolute top-0 left-0 right-0 h-1.5 z-50 cursor-ns-resize" onMouseDown={(e) => startResize("n", "ns-resize", e)} />
          <div className="absolute bottom-0 left-0 right-0 h-1.5 z-50 cursor-ns-resize" onMouseDown={(e) => startResize("s", "ns-resize", e)} />
          <div className="absolute top-0 bottom-0 left-0 w-1.5 z-50 cursor-ew-resize" onMouseDown={(e) => startResize("w", "ew-resize", e)} />
          <div className="absolute top-0 bottom-0 right-0 w-1.5 z-50 cursor-ew-resize" onMouseDown={(e) => startResize("e", "ew-resize", e)} />

          <div className="absolute top-0 left-0 w-3 h-3 z-50 cursor-nwse-resize" onMouseDown={(e) => startResize("nw", "nwse-resize", e)} />
          <div className="absolute top-0 right-0 w-3 h-3 z-50 cursor-nesw-resize" onMouseDown={(e) => startResize("ne", "nesw-resize", e)} />
          <div className="absolute bottom-0 left-0 w-3 h-3 z-50 cursor-nesw-resize" onMouseDown={(e) => startResize("sw", "nesw-resize", e)} />
          <div className="absolute bottom-0 right-0 w-3 h-3 z-50 cursor-nwse-resize" onMouseDown={(e) => startResize("se", "nwse-resize", e)} />
        </>
      )}

      {/* Header — גם ידית הגרירה של החלונית. לחיצה על כפתור בתוכה אינה מתחילה גרירה. */}
      <div
        className="flex items-center justify-between gap-2 px-3 py-2 border-b bg-muted/30 rounded-t-lg touch-none cursor-grab active:cursor-grabbing"
        title="גרירה מזיזה את החלונית"
        onPointerDown={(event) => {
          if ((event.target as HTMLElement).closest("button")) return;
          beginMove(event, panelPos);
        }}
        onPointerMove={(event) => continueMove(event, panelSize)}
        onPointerUp={endMove}
      >
        <div className="flex items-center gap-2 min-w-0">
          <ListChecks className="w-4 h-4 text-primary shrink-0" />
          <h3 className="text-sm font-semibold truncate">תמלולים בתהליך</h3>
          {activeCount > 0 && (
            <Badge variant="default" className="text-[10px] h-5 px-1.5">
              {activeCount} פעיל{activeCount > 1 ? 'ים' : ''}
            </Badge>
          )}
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          {state === "expanded" && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-6 w-6 p-0"
                  title="אפשרויות תצוגה"
                >
                  <SlidersHorizontal className="w-3.5 h-3.5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="text-right [&]:rtl">
                <DropdownMenuItem onClick={() => setViewMode("comfortable")}>
                  <span className="ml-2 w-4 inline-block">{viewMode === "comfortable" ? "✓" : ""}</span>
                  תצוגה נוחה
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setViewMode("compact")}>
                  <span className="ml-2 w-4 inline-block">{viewMode === "compact" ? "✓" : ""}</span>
                  תצוגה קומפקטית
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setViewMode("filename")}>
                  <span className="ml-2 w-4 inline-block">{viewMode === "filename" ? "✓" : ""}</span>
                  שם קובץ בלבד
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setViewMode("multiline")}>
                  <span className="ml-2 w-4 inline-block">{viewMode === "multiline" ? "✓" : ""}</span>
                  שתי שורות
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <Button
            size="sm"
            variant="ghost"
            className="h-6 w-6 p-0"
            onClick={() => setState("minimized")}
            title="מזער לעיגול"
            aria-label="מזער לעיגול"
          >
            <ChevronDown className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Body — only when expanded */}
      {state === "expanded" && (
        <ScrollArea style={{ height: `${bodyHeight}px` }}>
          <div className="px-2 pt-2 pb-1 flex items-center gap-1.5">
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="חיפוש קובץ..."
              className="h-7 text-[11px]"
            />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm" className="h-7 px-2 text-[11px]">
                  <ArrowUpDown className="w-3 h-3 ml-1" />
                  מיון
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="text-right [&]:rtl">
                <DropdownMenuItem onClick={() => setSortMode("newest")}>
                  <span className="ml-2 w-4 inline-block">{sortMode === "newest" ? "✓" : ""}</span>
                  מהחדש לישן
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setSortMode("oldest")}>
                  <span className="ml-2 w-4 inline-block">{sortMode === "oldest" ? "✓" : ""}</span>
                  מהישן לחדש
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setSortMode("status")}>
                  <span className="ml-2 w-4 inline-block">{sortMode === "status" ? "✓" : ""}</span>
                  לפי סטטוס
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => setSortMode("name")}>
                  <span className="ml-2 w-4 inline-block">{sortMode === "name" ? "✓" : ""}</span>
                  לפי שם
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          <div className="p-2 space-y-1.5">
            {visibleJobs.map(job => {
              const config = statusConfig[job.status] || statusConfig.pending;
              const StatusIcon = config.icon;
              const isActive = ['uploading', 'pending', 'processing'].includes(job.status);

              return (
                <div
                  key={job.id}
                  className={`flex items-start gap-2 rounded-md border border-border bg-card hover:bg-muted/40 transition-colors ${
                    viewMode === "comfortable" ? "p-2" : viewMode === "multiline" ? "p-2" : "p-1.5"
                  }`}
                >
                  <StatusIcon
                    className={`w-4 h-4 shrink-0 mt-0.5 ${config.className} ${isActive ? 'animate-spin' : ''}`}
                  />
                  <div className="flex-1 min-w-0 text-right">
                    <p className={`${viewMode === "compact" ? "text-[11px]" : "text-xs"} font-medium ${viewMode === "multiline" ? "whitespace-normal break-words leading-4" : "truncate"}`}>
                      {job.file_name || 'קובץ אודיו'}
                    </p>
                    {viewMode !== "filename" && (
                      <>
                        <div className="flex items-center gap-1.5 mt-0.5 text-[10px] text-muted-foreground">
                          <Badge variant="outline" className="text-[9px] py-0 px-1 h-4">{job.engine}</Badge>
                          <span>{config.label}</span>
                          {(viewMode === "comfortable" || viewMode === "multiline") && (
                            <>
                              <span>·</span>
                              <span>{formatTime(job.created_at)}</span>
                            </>
                          )}
                        </div>
                        {isActive && (
                          <div className={`${viewMode === "compact" ? "mt-0.5" : "mt-1"}`}>
                            <Progress value={job.progress} className="h-1" />
                          </div>
                        )}
                        {(viewMode === "comfortable" || viewMode === "multiline") && job.status === 'failed' && job.error_message && (
                          <p className="text-[10px] text-destructive mt-0.5 truncate" title={job.error_message}>
                            {job.error_message}
                          </p>
                        )}
                      </>
                    )}
                  </div>
                  <div className="flex flex-col items-center gap-0.5 shrink-0">
                    {job.status === 'completed' && job.result_text && (
                      <Button
                        size="sm"
                        variant="default"
                        className="h-6 w-6 p-0"
                        title="פתח בעורך"
                        onClick={() => navigate('/text-editor', { state: { text: job.result_text } })}
                      >
                        <FileText className="w-3 h-3" />
                      </Button>
                    )}
                    {job.status === 'failed' && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-6 w-6 p-0"
                        title="נסה שוב"
                        onClick={() => retryJob(job.id)}
                      >
                        <RefreshCw className="w-3 h-3" />
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 w-6 p-0 text-muted-foreground hover:text-destructive"
                      title="מחק"
                      onClick={() => deleteJob(job.id)}
                    >
                      <Trash2 className="w-3 h-3" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </ScrollArea>
      )}

      {/* Footer link to full panel */}
      {state === "expanded" && (
        <div className="px-3 py-1.5 border-t bg-muted/20 rounded-b-lg">
          <button
            onClick={() => navigate('/transcribe')}
            className="text-[11px] text-primary hover:underline w-full text-right"
          >
            פתח את עמוד התמלולים המלא ←
          </button>
        </div>
      )}
    </Card>
  );
};
