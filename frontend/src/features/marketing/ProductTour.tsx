import { useState, type KeyboardEvent } from "react";
import { ArrowUpRight, Building2, GraduationCap, WalletCards } from "lucide-react";
import { BrandMark } from "../../components/Brand";

const areas = [
  { id: "kurum", label: "Kurum", icon: Building2, title: "Kurum yönetimi", description: "Kurum bilgilerine ve şube yönetimine tek panelden ulaşın.", image: "/images/scs360-product-organization.webp", alt: "SCS360 kurum yönetimi ekran görüntüsü" },
  { id: "egitim", label: "Eğitim", icon: GraduationCap, title: "Öğretmen çalışma alanı", description: "Öğretmenler kendi sınıfları, yoklama ve öğrenci işlemlerine ulaşır.", image: "/images/scs360-product-teacher.webp", alt: "SCS360 öğretmen portalı ekran görüntüsü" },
  { id: "finans", label: "Finans", icon: WalletCards, title: "Borç ve tahsilat takibi", description: "Dönem borçları ve tahsilat kayıtlarını yetkinize göre inceleyin.", image: "/images/scs360-product-finance.webp", alt: "SCS360 finans ekran görüntüsü" },
];

export function ProductTour() {
  const [active, setActive] = useState(0);
  const area = areas[active];
  function changeWithKeyboard(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next: number;
    if (event.key === "ArrowRight") next = (index + 1) % areas.length;
    else if (event.key === "ArrowLeft") next = (index + areas.length - 1) % areas.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = areas.length - 1;
    else return;
    event.preventDefault(); setActive(next); document.getElementById(`product-tab-${areas[next].id}`)?.focus();
  }
  return <div className="marketing-product-stage" id="urun">
    <section className="marketing-product" aria-label="SCS360 ürün turu">
      <div className="marketing-product-bar"><span><BrandMark size={24} /><strong>SCS360</strong></span><span className="marketing-product-label">Ürün turu</span></div>
      <div className="marketing-product-tabs" role="tablist" aria-label="Ürün alanları">
        {areas.map((item, index) => <button type="button" key={item.id} id={`product-tab-${item.id}`} role="tab" aria-selected={index === active}
          aria-controls={`product-panel-${item.id}`} tabIndex={index === active ? 0 : -1} onClick={() => setActive(index)} onKeyDown={(event) => changeWithKeyboard(event, index)}><item.icon size={16} />{item.label}</button>)}
      </div>
      <div className="marketing-product-body" role="tabpanel" id={`product-panel-${area.id}`} aria-labelledby={`product-tab-${area.id}`} tabIndex={0}>
        <h2>{area.title}</h2><p>{area.description}</p>
        <a className="marketing-product-image" href={area.image} target="_blank" rel="noreferrer" aria-label={`${area.title} ekran görüntüsünü tam boy aç`}>
          <img src={area.image} alt={area.alt} width={1120} height={840} loading="lazy" decoding="async" />
          <ArrowUpRight size={20} aria-hidden="true" />
        </a>
      </div>
      <p className="marketing-product-caption">SCS360 test çalışma alanından alınan ekran görüntüsü.</p>
    </section>
  </div>;
}
