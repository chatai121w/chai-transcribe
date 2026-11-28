import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Palette, Tag, X } from "lucide-react";
import {
  type SpeakerFilter, isFilterActive, toggleSpeaker, toggleRole, rolesInUse,
  filterSummary, EMPTY_FILTER,
} from "@/lib/speakerFilter";

/**
 * סרגל התצוגה של התמלול לפי דוברים:
 *   • בחירה מרובה של דוברים — לראות רק את מי שרוצים
 *   • סינון לפי סיווג — "כל התלמידים" בלחיצה אחת
 *   • סיווג מהיר של דובר, בלי לעבור ללשונית אחרת
 *   • מתג: לצבוע את הטקסט לפי דובר, או להציג אותו בצבע אחיד
 */

export interface RoleOption { value: string; label: string }

interface Props {
  speakers: string[];
  nameOf: (speaker: string) => string;
  countOf: (speaker: string) => number;
  colorOf: (speaker: string) => string;
  roles: Record<string, string>;
  roleOptions: RoleOption[];
  filter: SpeakerFilter;
  onFilterChange: (next: SpeakerFilter) => void;
  onSetRole: (speaker: string, role: string) => void;
  colorBySpeaker: boolean;
  onColorBySpeakerChange: (on: boolean) => void;
  totalCount: number;
}

const NO_ROLE = "__none__";

export function SpeakerFilterBar({
  speakers, nameOf, countOf, colorOf, roles, roleOptions, filter, onFilterChange,
  onSetRole, colorBySpeaker, onColorBySpeakerChange, totalCount,
}: Props) {
  const active = isFilterActive(filter);
  const usedRoles = rolesInUse(speakers, roles);
  const roleLabel = (value: string) => roleOptions.find((option) => option.value === value)?.label ?? value;
  const summary = filterSummary(filter, speakers, roles);
  const chip = "flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs transition-all";
  const chipOn = "bg-primary text-primary-foreground border-primary";
  const chipOff = "hover:bg-muted/50";

  return (
    <div className="mb-2 space-y-1.5 rounded-lg border bg-muted/20 p-2" dir="rtl" data-testid="speaker-filter-bar">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] text-muted-foreground">הצג:</span>
        <button
          type="button"
          className={`${chip} ${!active ? chipOn : chipOff}`}
          aria-pressed={!active}
          data-testid="speaker-filter-all"
          onClick={() => onFilterChange(EMPTY_FILTER)}
        >
          הכול ({totalCount})
        </button>
        {speakers.map((speaker) => {
          const on = filter.speakers.includes(speaker);
          return (
            <button
              key={speaker}
              type="button"
              className={`${chip} ${on ? chipOn : chipOff}`}
              aria-pressed={on}
              data-testid="speaker-filter-chip"
              data-speaker={speaker}
              data-selected={on ? "true" : "false"}
              onClick={() => onFilterChange(toggleSpeaker(filter, speaker))}
            >
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: colorOf(speaker) }} />
              {nameOf(speaker)} ({countOf(speaker)})
            </button>
          );
        })}

        {/* סיווג מהיר — לא צריך לעבור ללשונית אחרת כדי לומר מי המרצה */}
        <Popover>
          <PopoverTrigger asChild>
            <Button type="button" size="sm" variant="outline" className="h-6 gap-1 px-2 text-[11px]" data-testid="speaker-classify-open">
              <Tag className="h-3 w-3" />
              סווג דוברים
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-72 space-y-2" dir="rtl">
            <p className="text-xs font-medium">מי כל דובר?</p>
            <p className="text-[11px] text-muted-foreground">אחרי הסיווג אפשר לסנן לפיו — למשל לראות רק את התלמידים.</p>
            {speakers.map((speaker) => (
              <div key={speaker} className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: colorOf(speaker) }} />
                <span className="min-w-0 flex-1 truncate text-xs">{nameOf(speaker)}</span>
                <Select
                  value={roles[speaker] || NO_ROLE}
                  onValueChange={(value) => onSetRole(speaker, value === NO_ROLE ? "" : value)}
                >
                  <SelectTrigger className="h-7 w-[130px] text-xs" data-testid="speaker-classify-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {roleOptions.map((option) => (
                      <SelectItem key={option.value || NO_ROLE} value={option.value || NO_ROLE} className="text-xs">
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            ))}
          </PopoverContent>
        </Popover>
      </div>

      {usedRoles.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" data-testid="speaker-filter-roles">
          <span className="text-[11px] text-muted-foreground">לפי סיווג:</span>
          {usedRoles.map((role) => {
            const on = filter.roles.includes(role);
            return (
              <button
                key={role}
                type="button"
                className={`${chip} ${on ? chipOn : chipOff}`}
                aria-pressed={on}
                data-testid="role-filter-chip"
                data-role={role}
                data-selected={on ? "true" : "false"}
                onClick={() => onFilterChange(toggleRole(filter, role))}
              >
                {roleLabel(role)}
              </button>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1.5">
          <Palette className="h-3.5 w-3.5 text-muted-foreground" />
          <Label htmlFor="color-by-speaker" className="text-xs">צבע לפי דובר</Label>
          <Switch
            id="color-by-speaker"
            checked={colorBySpeaker}
            onCheckedChange={onColorBySpeakerChange}
            data-testid="color-by-speaker-toggle"
          />
        </div>
        {summary && (
          <span className="text-[11px] text-muted-foreground" data-testid="speaker-filter-summary">{summary}</span>
        )}
        {active && (
          <button
            type="button"
            className="flex items-center gap-0.5 text-[11px] text-muted-foreground underline"
            data-testid="speaker-filter-clear"
            onClick={() => onFilterChange(EMPTY_FILTER)}
          >
            <X className="h-3 w-3" />
            נקה סינון
          </button>
        )}
      </div>
    </div>
  );
}

export default SpeakerFilterBar;
