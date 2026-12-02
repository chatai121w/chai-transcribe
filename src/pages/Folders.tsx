import { useNavigate } from "react-router-dom";
import { FileManager } from "@/components/file-manager/FileManager";
import { Button } from "@/components/ui/button";
import { ArrowRight, FolderOpen } from "lucide-react";

const Folders = () => {
  const navigate = useNavigate();

  return (
    <div className="min-h-screen bg-background p-4 md:p-6" dir="rtl">
      <div className="max-w-[1600px] mx-auto space-y-4">
        <div className="flex items-center justify-between">
          <div className="text-right">
            <h1 className="text-3xl font-bold flex items-center gap-3 bg-gradient-to-r from-primary to-accent bg-clip-text text-transparent">
              <FolderOpen className="w-8 h-8 text-primary" />
              ניהול תיקיות
            </h1>
            <p className="text-sm text-muted-foreground mt-1">
              סייר קבצים מלא · גרירה · העתקה והדבקה במקלדת · בחירה מרובה · גוגל דרייב
            </p>
          </div>
          <Button variant="outline" onClick={() => navigate("/")} className="gap-2">
            <ArrowRight className="w-4 h-4" /> חזרה לדשבורד
          </Button>
        </div>

        <FileManager />
      </div>
    </div>
  );
};

export default Folders;
