import { Calendar, Clock } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader, LoadingState, ErrorState, Field, Modal } from "../../components/ui";
import { api, apiMessage } from "../../lib/api";
import { useWorkspaceUser } from "../../lib/workspaceUser";
import { hasPermission, useAuthStore } from "../../stores/auth";
import { usePlatformWorkspace } from "../../stores/platformWorkspace";
import type { ApiResponse, DataRecord, Paginated } from "../../types/api";

interface SchedulePeriod { subject: string; time?: string; room_number?: string | null }
interface ScheduleDay { day: string; periods?: SchedulePeriod[] }
interface ClassChoice { id: string; name: string }

function ClassSchedule({ writable }: { writable: boolean }) {
  const [choices, setChoices] = useState<Paginated<ClassChoice>>();
  const [classPage, setClassPage] = useState(1);
  const [classId, setClassId] = useState("");
  const [schedule, setSchedule] = useState<ScheduleDay[] | null>(null);
  const [classesError, setClassesError] = useState("");
  const [scheduleError, setScheduleError] = useState("");
  const [message, setMessage] = useState("");
  const [editor, setEditor] = useState<{ day: number; period: number; subject: string; room: string }>();
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const path = `/classes/${classId}/schedule`;

  useEffect(() => {
    const controller = new AbortController();
    api.get<ApiResponse<Paginated<ClassChoice>>>("/classes", {
      params: { page: classPage, page_size: 100 }, signal: controller.signal,
    }).then(({ data }) => { if (!controller.signal.aborted) setChoices(data.data); })
      .catch((error) => { if (!controller.signal.aborted) setClassesError(apiMessage(error)); });
    return () => controller.abort();
  }, [classPage]);

  useEffect(() => {
    if (!classId) return;
    const controller = new AbortController();
    api.get<ApiResponse<ScheduleDay[]>>(path, { signal: controller.signal })
      .then(({ data }) => { if (!controller.signal.aborted) setSchedule(data.data); })
      .catch((error) => { if (!controller.signal.aborted) setScheduleError(apiMessage(error)); });
    return () => controller.abort();
  }, [classId, path]);

  function selectClass(id: string) {
    setClassId(id);
    setSchedule(null);
    setScheduleError("");
    setMessage("");
  }

  function changeClassPage(page: number) {
    selectClass("");
    setChoices(undefined);
    setClassesError("");
    setClassPage(page);
  }

  async function save() {
    if (!writable || !editor || !schedule || saving || !editor.subject.trim()) return;
    setSaving(true);
    setSaveError("");
    setMessage("");
    try {
      const latest = await api.get<ApiResponse<ScheduleDay[]>>(path);
      if (JSON.stringify(latest.data.data) !== JSON.stringify(schedule)) {
        setSchedule(latest.data.data);
        setEditor(undefined);
        setScheduleError("Program değişti. Güncel dersi yeniden seçin.");
        return;
      }
      const subject = editor.subject.trim(), room_number = editor.room.trim() || null;
      const updated = schedule.map((day, index) => index === editor.day ? {
        ...day, periods: (day.periods ?? []).map((period, index) => index === editor.period ? { ...period, subject, room_number } : period),
      } : day);
      const result = await api.put<ApiResponse<ScheduleDay[]>>(path, { schedule_data: updated });
      if (!result.data.success) throw new Error("Ders kaydı onaylanmadı.");
      const saved = await api.get<ApiResponse<ScheduleDay[]>>(path);
      const period = saved.data.data[editor.day]?.periods?.[editor.period];
      if (period?.subject !== subject || (period.room_number ?? null) !== room_number) {
        throw new Error("Ders kaydı sunucudan doğrulanamadı.");
      }
      setSchedule(saved.data.data);
      setScheduleError("");
      setEditor(undefined);
      setMessage("Ders kaydedildi.");
    } catch (error) {
      setSaveError(apiMessage(error));
    } finally {
      setSaving(false);
    }
  }

  return <section className="card">
    <div className="card-head"><h2>Sınıfın haftalık programı</h2></div>
    <div className="card-pad">
      {classesError ? <ErrorState message={classesError} /> : !choices ? <LoadingState label="Sınıflar yükleniyor" /> :
        <Field label="Sınıf"><select value={classId} onChange={(event) => selectClass(event.target.value)}>
          <option value="">{choices.items.length ? "Sınıf seçin" : "Bu kapsamda sınıf bulunamadı"}</option>
          {choices.items.map((choice) => <option key={choice.id} value={choice.id}>{choice.name}</option>)}
        </select></Field>}
      {choices && choices.total_pages > 1 && <div className="pagination">
        <button className="btn btn-secondary" disabled={classPage === 1} onClick={() => changeClassPage(classPage - 1)}>Önceki sınıflar</button>
        <span>{classPage} / {choices.total_pages}</span>
        <button className="btn btn-secondary" disabled={classPage === choices.total_pages} onClick={() => changeClassPage(classPage + 1)}>Sonraki sınıflar</button>
      </div>}
      {message && <p role="status">{message}</p>}
      {scheduleError && <p role="alert">{scheduleError}</p>}
      {classId && !schedule && !scheduleError && <LoadingState label="Ders programı yükleniyor" />}
      {schedule && (schedule.every((day) => !day.periods?.length) ? <p>Bu sınıf için kayıtlı ders programı yok.</p> :
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>Gün</th><th>Saat</th><th>Ders</th><th>Derslik</th>{writable && <th>İşlem</th>}</tr></thead>
          <tbody>{schedule.flatMap((day, dayIndex) => (day.periods ?? []).map((period, periodIndex) =>
            <tr key={`${dayIndex}-${periodIndex}`}>
              <td>{day.day}</td><td>{period.time || "—"}</td><td>{period.subject}</td><td>{period.room_number || "—"}</td>
              {writable && <td><button className="btn btn-secondary" onClick={() => {
                setSaveError("");
                setEditor({ day: dayIndex, period: periodIndex, subject: period.subject ?? "", room: period.room_number ?? "" });
              }}>Düzenle</button></td>}
            </tr>))}</tbody>
        </table></div>)}
      {editor && <Modal open title="Dersi düzenle" onClose={() => { if (!saving) setEditor(undefined); }}>
        <form className="form-grid" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <Field label="Ders adı" required><input required maxLength={160} disabled={saving} value={editor.subject} onChange={(event) => setEditor({ ...editor, subject: event.target.value })} /></Field>
          <Field label="Derslik"><input maxLength={60} disabled={saving} value={editor.room} onChange={(event) => setEditor({ ...editor, room: event.target.value })} /></Field>
          {saveError && <p role="alert">{saveError}</p>}
          <button className="btn btn-primary" type="submit" disabled={saving || !editor.subject.trim()}>{saving ? "Kaydediliyor…" : "Dersi kaydet"}</button>
        </form>
      </Modal>}
    </div>
  </section>;
}

export function TimetablePage() {
  const [slots, setSlots] = useState<DataRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const viewer = useWorkspaceUser();
  const session = useAuthStore((state) => state.sessionVersion);
  const workspace = usePlatformWorkspace((state) => state.selectionVersion);

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        const res = await api.get<ApiResponse<DataRecord[]>>("/timetable/slots");
        setSlots(res.data.data || []);
      } catch (err) {
        setError(apiMessage(err));
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  return (
    <>
      <PageHeader
        eyebrow="Akademik"
        title="Ders Programı"
        description="Sınıfların haftalık ders programı ve ders saatleri"
      />
      {viewer?.organization_id && hasPermission(viewer, "class.read") &&
        <ClassSchedule key={`${session}-${workspace}`} writable={hasPermission(viewer, "class.write")} />}
      <div className="card" style={{ marginTop: 18 }}>
        <div className="card-head">
          <h2>Ders Slotları</h2>
          <span className="badge badge-green">{String(slots.length)}</span>
        </div>
        <div className="card-pad">
          {loading ? <LoadingState label="Ders saatleri yükleniyor" /> : error ? <ErrorState message={error} /> : slots.length === 0 ? (
            <p style={{ color: "#5e6c6d" }}>Henüz ders slotu oluşturulmadı</p>
          ) : (
            <div className="table-wrap"><table className="data-table">
              <thead>
                <tr>
                  <th>Gün</th>
                  <th>Saat</th>
                </tr>
              </thead>
              <tbody>
                {slots.map((slot) => (
                  <tr key={slot.id}>
                    <td><Calendar size={14} /> {String(slot.day ?? "—")}</td>
                    <td><Clock size={14} /> {String(slot.start_time)} - {String(slot.end_time)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </div>
      </div>
    </>
  );
}
