export interface StudyAttachment {
  filename: string;
  mime_type: string;
  content_base64: string;
}

export type StudyMode = "full" | "quick" | "notes_pdf" | "paper" | "youtube";

export async function filesToAttachments(
  fileList: FileList | File[] | null | undefined
): Promise<StudyAttachment[]> {
  const files = Array.from(fileList || []).slice(0, 6);

  const readOne = (file: File): Promise<StudyAttachment> =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || "");
        const base64 = result.includes(",") ? result.split(",")[1] : result;
        resolve({
          filename: file.name,
          mime_type: file.type || "application/octet-stream",
          content_base64: base64,
        });
      };
      reader.onerror = () => reject(new Error(`Could not read ${file.name}`));
      reader.readAsDataURL(file);
    });

  return Promise.all(files.map(readOne));
}

export function buildYouTubeSearchUrl(queryText: string): string {
  const clean = String(queryText || "").replace(/[`*_#>-]/g, "").trim();
  return `https://www.youtube.com/results?search_query=${encodeURIComponent(clean)}`;
}

export function exportNotesToPdf(title = "VAI Exam Notes", contentText = ""): void {
  const safeTitle = String(title || "VAI Exam Notes")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  const safeBody = String(contentText || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  const win = window.open("", "_blank", "width=900,height=700");
  if (!win) return;

  win.document.write(`
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8" />
        <title>${safeTitle}</title>
        <style>
          body {
            font-family: Arial, sans-serif;
            line-height: 1.55;
            padding: 28px;
            color: #111827;
            max-width: 820px;
            margin: 0 auto;
          }
          h1 {
            font-size: 20px;
            border-bottom: 2px solid #2563eb;
            padding-bottom: 8px;
            margin-bottom: 16px;
          }
          pre {
            white-space: pre-wrap;
            word-wrap: break-word;
            font-family: inherit;
            font-size: 13.5px;
          }
          @media print {
            body { padding: 12px; }
          }
        </style>
      </head>
      <body>
        <h1>${safeTitle}</h1>
        <pre>${safeBody}</pre>
        <script>
          window.onload = function () {
            window.focus();
            window.print();
          };
        </script>
      </body>
    </html>
  `);
  win.document.close();
}