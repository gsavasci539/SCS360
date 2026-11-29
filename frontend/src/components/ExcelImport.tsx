import { Upload, FileSpreadsheet, X } from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";
import { Modal } from "./ui";
import { useToast } from "./Toast";
import { api, apiMessage } from "../lib/api";
import type { ApiResponse } from "../types/api";

interface ImportResult {
  imported: number;
  errors: unknown[];
}

interface ExcelImportProps {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
  endpoint: string;
  title: string;
  description: string;
  templateColumns: { key: string; label: string; required?: boolean }[];
}

export function ExcelImport({ open, onClose, onSuccess, endpoint, title, description, templateColumns }: ExcelImportProps) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const { showToast } = useToast();

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = event.currentTarget.files?.[0];
    if (!selected) return;
    setResult(null);
    if (!/\.(xlsx|csv)$/i.test(selected.name)) {
      event.currentTarget.value = "";
      showToast("Geçersiz dosya", "Excel (.xlsx) veya CSV dosyası seçin.", "error");
      return;
    }
    setFile(selected);
  };

  const handleUpload = async () => {
    if (!file || uploading) return;

    setUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);

      const { data } = await api.post<ApiResponse<ImportResult>>(endpoint, formData);
      const response = data?.data;
      if (!data?.success || !response || !Number.isInteger(response.imported) || response.imported < 0 || !Array.isArray(response.errors)) {
        setFile(null);
        setResult("İçe aktarma sonucu doğrulanamadı. Yeniden yüklemeden önce listeyi kontrol edin.");
        return;
      }
      const { imported, errors } = response;
      setFile(null);
      if (imported > 0) onSuccess();
      if (errors.length > 0 || imported === 0) {
        setResult(`${imported} kayıt içe aktarıldı. ${errors.length} satır içe aktarılamadı.`);
        return;
      }
      showToast("İçe aktarma tamamlandı", `${imported} kayıt içe aktarıldı.`);
      onClose();
    } catch (e) {
      showToast("İçe aktarma başarısız", apiMessage(e), "error");
    } finally {
      setUploading(false);
    }
  };

  const downloadTemplate = () => {
    const headers = templateColumns.map(col => col.key).join(",");
    const blob = new Blob([headers + "\r\n"], { type: "text/csv;charset=utf-8;" });
    const link = document.createElement("a");
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.download = `${title.replace(/\s+/g, "_").toLowerCase()}_template.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <Modal
      open={open}
      title={title}
      description={description}
      onClose={onClose}
      actions={
        <>
          <button className="btn btn-secondary" onClick={onClose} disabled={uploading}>
            Vazgeç
          </button>
          <button
            className="btn btn-secondary"
            onClick={downloadTemplate}
            disabled={uploading}
          >
            <FileSpreadsheet size={16} />Şablon İndir
          </button>
          <button
            className="btn btn-primary"
            onClick={handleUpload}
            disabled={!file || uploading}
          >
            <Upload size={16} />
            {uploading ? "Yükleniyor..." : "İçe Aktar"}
          </button>
        </>
      }
    >
      <div style={{ padding: "20px 0" }}>
        {result && <p role="status">{result}</p>}
        {!file ? (
          <div>
            <button
              type="button"
              disabled={uploading}
              style={{
                border: "2px dashed var(--line)",
                borderRadius: 12,
                padding: "40px",
                width: "100%",
                background: "transparent",
                textAlign: "center",
                cursor: "pointer",
                transition: "all 0.2s"
              }}
              onClick={() => fileInput.current?.click()}
              onMouseEnter={(e) => e.currentTarget.style.borderColor = "var(--brand)"}
              onMouseLeave={(e) => e.currentTarget.style.borderColor = "var(--line)"}
            >
              <Upload size={32} style={{ color: "var(--muted)", marginBottom: 12 }} />
              <span style={{ display: "block", color: "var(--muted)", marginBottom: 8 }}>Dosya seçin</span>
              <small style={{ color: "var(--muted)" }}>Excel (.xlsx) veya CSV (.csv)</small>
            </button>
            <input
              ref={fileInput}
              aria-label="İçe aktarılacak dosya"
              type="file"
              accept=".xlsx,.csv"
              onChange={handleFileChange}
              style={{ display: "none" }}
            />
          </div>
        ) : (
          <div
            style={{
              border: "1px solid var(--line)",
              borderRadius: 12,
              padding: "16px",
              display: "flex",
              alignItems: "center",
              gap: 12
            }}
          >
            <div
              style={{
                display: "grid",
                placeItems: "center",
                width: 40,
                height: 40,
                borderRadius: 8,
                background: "#e9f3ef",
                color: "var(--brand)"
              }}
            >
              <FileSpreadsheet size={20} />
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <strong style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {file.name}
              </strong>
              <small style={{ color: "var(--muted)" }}>
                {(file.size / 1024).toFixed(1)} KB
              </small>
            </div>
            <button
              className="btn btn-ghost btn-icon"
              onClick={() => setFile(null)}
              disabled={uploading}
            >
              <X size={16} />
            </button>
          </div>
        )}

        <div style={{ marginTop: 20 }}>
          <h4 style={{ fontSize: 13, fontWeight: 700, marginBottom: 12 }}>Gerekli Sütunlar:</h4>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {templateColumns.map((col) => (
              <span
                key={col.key}
                style={{
                  padding: "4px 10px",
                  background: col.required ? "#fee2e2" : "#f3f4f6",
                  borderRadius: 6,
                  fontSize: 12,
                  color: col.required ? "#dc2626" : "var(--muted)"
                }}
              >
                {col.label}
                {col.required && " *"}
              </span>
            ))}
          </div>
        </div>
      </div>
    </Modal>
  );
}
