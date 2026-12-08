-- בדיקת תמלולים בענן (08.12.2026)
--
-- מה זה: הטלפון בודק ומתקן את הטקסט הנכון של הקלטות המבחן גם כשהמחשב כבוי.
--   review_items   — המקומות לבדיקה. המחשב מעלה אותם (scripts/lab/cloud_review_sync.py) מתוך תור הבדיקה
--                    (scripts/lab/check_queue.py), עם הנוסחים, ההקשר, הזמנים וקטע שמע קצר.
--   review_answers — התשובות מהטלפון. המחשב מושך אותן, מחיל אותן באותה דרך כמו הבדיקה המקומית
--                    (קובץ התיקונים או קובץ ההכרעות בשמיעה), ומסמן applied_at. התנגשות נרשמת ב-conflict_note.
--   review-clips   — מאגר קבצים פרטי לקטעי השמע (אופוס, בערך 24 קילוביט לשנייה, החלון ועוד 1.5 שניות לכל צד).
--
-- הרשאות: כל שורה וכל קובץ שייכים לבעלים בלבד (owner_id / user_id = auth.uid(); בקבצים — התיקייה הראשונה
-- בנתיב היא מזהה המשתמש). אין גישה בלי התחברות. אין מפתח סודי בשום מקום: המחשב מתחבר כמשתמש רגיל.
--
-- אפשר להריץ שוב בלי נזק (IF NOT EXISTS, DROP POLICY IF EXISTS, CREATE OR REPLACE, ON CONFLICT DO NOTHING).

-- ------------------------------------------------------------------ המקומות לבדיקה
CREATE TABLE IF NOT EXISTS public.review_items (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id        uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  set_id          text NOT NULL,
  item_id         text NOT NULL,
  set_title       text,
  item_title      text,
  place_key       text NOT NULL,              -- מזהה המקום בתור הבדיקה: r:התחלה-סוף או s:מספר-מקום
  kind            text NOT NULL,              -- ref = מקום בסרגל, listen = מקום בדף השמיעה
  spot_id         integer,
  ref_start       integer,
  ref_end         integer,
  old_key         text,                       -- מילות הסרגל כשהמקום הועלה (כדי למצוא אותו אם הסרגל זז)
  tier            text NOT NULL,              -- a = חשד חזק, b = עוד לא הוכרע, c = חשד חלש
  priority        integer NOT NULL DEFAULT 0, -- הסדר בתור: קטן = קודם
  score           real,
  why             text,
  context_before  jsonb NOT NULL DEFAULT '[]'::jsonb,
  place           text NOT NULL DEFAULT '',   -- המקום המודגש (מה שבסרגל עכשיו / הנוסח הראשי)
  context_after   jsonb NOT NULL DEFAULT '[]'::jsonb,
  readings        jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{text, key, count, families, names, is_ref, is_main}]
  t0              real,                       -- המקום בהקלטה המלאה (שניות)
  t1              real,
  clip_path       text,                       -- נתיב הקטע במאגר review-clips
  clip_t0         real,                       -- תחילת הקטע בהקלטה המלאה
  clip_t1         real,
  status          text NOT NULL DEFAULT 'open',
  conflict_note   text,
  content_hash    text,
  source_version  text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.review_items DROP CONSTRAINT IF EXISTS review_items_kind_check;
ALTER TABLE public.review_items ADD CONSTRAINT review_items_kind_check CHECK (kind IN ('ref', 'listen'));
ALTER TABLE public.review_items DROP CONSTRAINT IF EXISTS review_items_tier_check;
ALTER TABLE public.review_items ADD CONSTRAINT review_items_tier_check CHECK (tier IN ('a', 'b', 'c'));
ALTER TABLE public.review_items DROP CONSTRAINT IF EXISTS review_items_status_check;
ALTER TABLE public.review_items ADD CONSTRAINT review_items_status_check
  CHECK (status IN ('open', 'answered', 'applied', 'conflict', 'closed'));

CREATE UNIQUE INDEX IF NOT EXISTS review_items_owner_place_uidx
  ON public.review_items (owner_id, set_id, item_id, place_key);
CREATE INDEX IF NOT EXISTS review_items_owner_status_idx
  ON public.review_items (owner_id, status, priority);

-- ------------------------------------------------------------------ התשובות מהטלפון
CREATE TABLE IF NOT EXISTS public.review_answers (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),   -- הטלפון יוצר את המזהה, כך ששליחה חוזרת לא מכפילה
  item_id         uuid NOT NULL REFERENCES public.review_items(id) ON DELETE CASCADE,
  user_id         uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  kind            text NOT NULL,              -- pick = בחר נוסח, typed = הקליד, unclear = לא ברור, undo = ביטול תשובה קודמת
  chosen_text     text,
  typed_text      text,
  certain         boolean NOT NULL DEFAULT false,
  names           jsonb NOT NULL DEFAULT '[]'::jsonb,
  old_key         text,
  undo_of         uuid,                       -- לביטול: התשובה שמבטלים
  device          text,
  answered_at     timestamptz NOT NULL DEFAULT now(),
  created_at      timestamptz NOT NULL DEFAULT now(),
  status          text NOT NULL DEFAULT 'pending',
  applied_at      timestamptz,
  apply_result    jsonb,
  conflict_note   text
);

ALTER TABLE public.review_answers DROP CONSTRAINT IF EXISTS review_answers_kind_check;
ALTER TABLE public.review_answers ADD CONSTRAINT review_answers_kind_check
  CHECK (kind IN ('pick', 'typed', 'unclear', 'undo'));
ALTER TABLE public.review_answers DROP CONSTRAINT IF EXISTS review_answers_status_check;
ALTER TABLE public.review_answers ADD CONSTRAINT review_answers_status_check
  CHECK (status IN ('pending', 'applied', 'conflict', 'error'));
ALTER TABLE public.review_answers DROP CONSTRAINT IF EXISTS review_answers_text_len_check;
ALTER TABLE public.review_answers ADD CONSTRAINT review_answers_text_len_check
  CHECK (coalesce(length(chosen_text), 0) <= 400 AND coalesce(length(typed_text), 0) <= 400);

CREATE INDEX IF NOT EXISTS review_answers_user_pending_idx
  ON public.review_answers (user_id, applied_at, created_at);
CREATE INDEX IF NOT EXISTS review_answers_item_idx ON public.review_answers (item_id);

-- ------------------------------------------------------------------ זמן עדכון, ומצב המקום אחרי תשובה
CREATE OR REPLACE FUNCTION public.review_touch_updated_at()
RETURNS trigger LANGUAGE plpgsql SET search_path = public AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS review_items_touch ON public.review_items;
CREATE TRIGGER review_items_touch BEFORE UPDATE ON public.review_items
  FOR EACH ROW EXECUTE FUNCTION public.review_touch_updated_at();

-- תשובה חדשה: המקום יוצא מהתור בכל המכשירים (answered). ביטול: חוזר לתור (open).
-- רץ בהרשאות המשתמש שענה (לא SECURITY DEFINER), ולכן משנה רק מקום שלו.
CREATE OR REPLACE FUNCTION public.review_mark_item_answered()
RETURNS trigger LANGUAGE plpgsql SET search_path = public AS $$
BEGIN
  IF NEW.kind = 'undo' THEN
    UPDATE public.review_items SET status = 'open', conflict_note = NULL
      WHERE id = NEW.item_id AND owner_id = auth.uid() AND status IN ('answered', 'applied');
  ELSE
    UPDATE public.review_items SET status = 'answered'
      WHERE id = NEW.item_id AND owner_id = auth.uid() AND status = 'open';
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS review_answers_mark_item ON public.review_answers;
CREATE TRIGGER review_answers_mark_item AFTER INSERT ON public.review_answers
  FOR EACH ROW EXECUTE FUNCTION public.review_mark_item_answered();

REVOKE ALL ON FUNCTION public.review_touch_updated_at() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.review_mark_item_answered() FROM PUBLIC, anon;

-- ------------------------------------------------------------------ הרשאות: רק הבעלים
ALTER TABLE public.review_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_answers ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.review_items FROM anon;
REVOKE ALL ON public.review_answers FROM anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.review_items TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.review_answers TO authenticated;

DROP POLICY IF EXISTS "review_items owner select" ON public.review_items;
CREATE POLICY "review_items owner select" ON public.review_items
  FOR SELECT TO authenticated USING (owner_id = auth.uid());
DROP POLICY IF EXISTS "review_items owner insert" ON public.review_items;
CREATE POLICY "review_items owner insert" ON public.review_items
  FOR INSERT TO authenticated WITH CHECK (owner_id = auth.uid());
DROP POLICY IF EXISTS "review_items owner update" ON public.review_items;
CREATE POLICY "review_items owner update" ON public.review_items
  FOR UPDATE TO authenticated USING (owner_id = auth.uid()) WITH CHECK (owner_id = auth.uid());
DROP POLICY IF EXISTS "review_items owner delete" ON public.review_items;
CREATE POLICY "review_items owner delete" ON public.review_items
  FOR DELETE TO authenticated USING (owner_id = auth.uid());

-- תשובה: רק של המשתמש עצמו, ורק על מקום שלו
DROP POLICY IF EXISTS "review_answers owner select" ON public.review_answers;
CREATE POLICY "review_answers owner select" ON public.review_answers
  FOR SELECT TO authenticated USING (user_id = auth.uid());
DROP POLICY IF EXISTS "review_answers owner insert" ON public.review_answers;
CREATE POLICY "review_answers owner insert" ON public.review_answers
  FOR INSERT TO authenticated WITH CHECK (
    user_id = auth.uid()
    AND EXISTS (SELECT 1 FROM public.review_items i WHERE i.id = review_answers.item_id AND i.owner_id = auth.uid()));
DROP POLICY IF EXISTS "review_answers owner update" ON public.review_answers;
CREATE POLICY "review_answers owner update" ON public.review_answers
  FOR UPDATE TO authenticated USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid());
-- מחיקה: רק תשובה שעוד לא הוחלה במחשב (ביטול מהיר מהטלפון)
DROP POLICY IF EXISTS "review_answers owner delete unapplied" ON public.review_answers;
CREATE POLICY "review_answers owner delete unapplied" ON public.review_answers
  FOR DELETE TO authenticated USING (user_id = auth.uid() AND applied_at IS NULL);

-- ------------------------------------------------------------------ מאגר קטעי השמע (פרטי)
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('review-clips', 'review-clips', false, 2097152, ARRAY['audio/ogg', 'audio/webm', 'audio/mpeg'])
ON CONFLICT (id) DO NOTHING;

DROP POLICY IF EXISTS "review-clips owner read" ON storage.objects;
CREATE POLICY "review-clips owner read" ON storage.objects
  FOR SELECT TO authenticated
  USING (bucket_id = 'review-clips' AND (storage.foldername(name))[1] = auth.uid()::text);
DROP POLICY IF EXISTS "review-clips owner insert" ON storage.objects;
CREATE POLICY "review-clips owner insert" ON storage.objects
  FOR INSERT TO authenticated
  WITH CHECK (bucket_id = 'review-clips' AND (storage.foldername(name))[1] = auth.uid()::text);
DROP POLICY IF EXISTS "review-clips owner update" ON storage.objects;
CREATE POLICY "review-clips owner update" ON storage.objects
  FOR UPDATE TO authenticated
  USING (bucket_id = 'review-clips' AND (storage.foldername(name))[1] = auth.uid()::text)
  WITH CHECK (bucket_id = 'review-clips' AND (storage.foldername(name))[1] = auth.uid()::text);
DROP POLICY IF EXISTS "review-clips owner delete" ON storage.objects;
CREATE POLICY "review-clips owner delete" ON storage.objects
  FOR DELETE TO authenticated
  USING (bucket_id = 'review-clips' AND (storage.foldername(name))[1] = auth.uid()::text);
