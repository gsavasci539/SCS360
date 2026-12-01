import { GraduationCap } from "lucide-react";

export function CampusVisual({ about = false }: { about?: boolean }) {
  return <figure className={`marketing-campus${about ? " marketing-campus-about" : ""}`}>
    <img src="/images/scs360-school-office.webp" width={1440} height={960}
      alt="Bir okul ofisinde bilgisayar başında birlikte çalışan yönetici ve öğretmen"
      decoding="async" fetchPriority={about ? "auto" : "high"} />
    <figcaption><span><GraduationCap size={21} /><strong>Okulun günlük işleyişi</strong></span><small>Temsili okul ortamı.</small></figcaption>
  </figure>;
}
