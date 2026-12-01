import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useToast } from "../components/Toast";
import { closeCurrentSession } from "./api";

export function useLogout() {
  const [loggingOut, setLoggingOut] = useState(false);
  const navigate = useNavigate();
  const { showToast } = useToast();

  async function logout() {
    setLoggingOut(true);
    try {
      const result = await closeCurrentSession();
      if (result === "superseded") return;
      if (result === "unconfirmed") {
        showToast("Sunucuda oturum kapatılamadı", "Bağlantınızı kontrol edip yeniden deneyin.", "error");
        return;
      }
      if (result === "confirmed") showToast("Oturum kapatıldı");
      if (result === "local-only") {
        showToast("Bu tarayıcıdaki oturum temizlendi", "Sunucudaki oturumun kapatılması doğrulanamadı.", "error");
      }
      navigate("/login", { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  return { logout, loggingOut };
}
