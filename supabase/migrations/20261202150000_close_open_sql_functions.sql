-- חסימת שתי פונקציות שמריצות כל פקודה בהרשאות הבעלים.
--
-- 02.12.2026: נמצא במסד החי ששתיהן היו פתוחות לכל אחד, גם בלי התחברות. החסימה מ-13.03.2026
-- נכתבה אז, אבל לא הייתה בתוקף במסד. הן נשארות זמינות רק לשרת עצמו (service_role), שפונקציית
-- השרת run-migration פועלת בשמו אחרי שבדקה שהפונה הוא מנהל.
--
-- אפשר להריץ שוב בלי נזק.

REVOKE ALL ON FUNCTION public.exec_sql_return(text) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.execute_sql_admin(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.exec_sql_return(text) TO service_role;
GRANT EXECUTE ON FUNCTION public.execute_sql_admin(text) TO service_role;
