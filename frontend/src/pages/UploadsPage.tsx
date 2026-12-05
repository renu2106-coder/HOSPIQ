import React, { useEffect, useState, useRef } from 'react';
import { UploadedFile, UploadPermissions } from '../types';
import { api } from '../services/api';
import {
  UploadCloud, FileText, CheckCircle2, AlertTriangle,
  Eye, RefreshCw, Zap, ClipboardPaste, Lock
} from 'lucide-react';

const SAMPLE_DIGITALIZED_REPORT = `Patient Name : Mr. Ramesh Naidu
Age/Gender : 47Y / Male
Patient Id : 8845120
Consultant : Dr. Dakshina Murthy D
Report Date : 25-Nov-2026
DEPARTMENT OF HAEMATOLOGY & RADIOLOGY
Haemoglobin : 11.2 gm%
Platelet Count : 1.32 Lakhs/cumm
ESR (Erythrocyte Sedimentation Rate) : 44 mm 1st hour
CRP : 14.5 mg/L
X-RAY CHEST PA VIEW
Findings: Mild cardiomegaly with clear costophrenic angles. No active lung parenchymal lesion or bony injury noted.
Impression: Borderline cardiomegaly; clinical correlation advised.`;

interface UploadsPageProps {
  currentRole?: string;
  onOpenPatient?: (patientId: string, tab: 'patients' | 'hub') => void;
  onDatabaseSynced?: () => void;
}

export const UploadsPage: React.FC<UploadsPageProps> = ({
  currentRole = 'Doctor',
  onOpenPatient,
  onDatabaseSynced,
}) => {
  const [uploads, setUploads] = useState<UploadedFile[]>([]);
  const [patientsList, setPatientsList] = useState<any[]>([]);
  const [permissions, setPermissions] = useState<UploadPermissions | null>(null);
  const [selectedDepartment, setSelectedDepartment] = useState('Laboratory');
  const [targetPatientId, setTargetPatientId] = useState('');
  const [autoSyncOnUpload, setAutoSyncOnUpload] = useState(true);
  const [ingestMode, setIngestMode] = useState<'file' | 'text'>('file');
  const [rawReportText, setRawReportText] = useState('');
  const [reportLabel, setReportLabel] = useState('Hospital_Digital_Report.txt');
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [syncingAll, setSyncingAll] = useState(false);
  const [selectedFilePreview, setSelectedFilePreview] = useState<UploadedFile | null>(null);
  const [normalizedDetails, setNormalizedDetails] = useState<any | null>(null);
  const [lastImpactPatients, setLastImpactPatients] = useState<any[]>([]);
  const [linkTargetPatientId, setLinkTargetPatientId] = useState('');
  const [linkPatientName, setLinkPatientName] = useState('');
  const [linkClinicalNotes, setLinkClinicalNotes] = useState('');
  const [linkingScan, setLinkingScan] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadPatientsList = async () => {
    try {
      const list = await api.patients.list();
      setPatientsList(list);
    } catch {
      // Non-blocking fallback
    }
  };

  const refreshLiveDbState = async () => {
    await Promise.all([
      loadUploads(),
      loadPatientsList(),
      api.dashboard.getMetrics().catch(() => null),
    ]);
    onDatabaseSynced?.();
  };

  useEffect(() => {
    loadPatientsList();
    api.uploads.getPermissions()
      .then((perm) => {
        setPermissions(perm);
        if (perm.allowed_departments && perm.allowed_departments.length > 0 && !perm.allowed_departments.includes(selectedDepartment)) {
          setSelectedDepartment(perm.allowed_departments[0]);
        }
      })
      .catch(() => null);
  }, [currentRole]);

  const canUpload = currentRole !== 'Patient' && (permissions ? permissions.can_upload : true);
  const canFullSync = permissions ? permissions.can_full_sync : ['Hospital Administrator', 'Doctor'].includes(currentRole);

  const handleLinkAndSync = async () => {
    if (!selectedFilePreview || !canUpload) return;
    if (!linkTargetPatientId.trim() && !linkPatientName.trim() && !linkClinicalNotes.trim()) {
      setStatusMessage({ type: 'error', text: 'Enter a Patient ID, Patient Name, or Clinical Notes to link this upload.' });
      return;
    }
    setLinkingScan(true);
    setStatusMessage(null);
    try {
      const res = await api.uploads.linkAndSync(selectedFilePreview.id, {
        target_patient_id: linkTargetPatientId.trim() || undefined,
        patient_name: linkPatientName.trim() || undefined,
        clinical_text: linkClinicalNotes.trim() || undefined,
        department: selectedFilePreview.source_department || selectedDepartment,
      });
      if (res.sync_summary?.patient_details) {
        setLastImpactPatients(res.sync_summary.patient_details);
      }
      await refreshLiveDbState();
      const refreshedList = await api.uploads.list();
      const updated = refreshedList.find((u) => u.id === selectedFilePreview.id) || {
        ...selectedFilePreview,
        patient_id_matched: res.matched_patient_id,
        validation_status: 'Synced & Reconciled',
        record_count: Math.max(selectedFilePreview.record_count, res.sync_summary?.records_ingested || 1),
      };
      inspectFile(updated);
      setStatusMessage({
        type: 'success',
        text: `Linked ${selectedFilePreview.original_filename} to ${res.matched_patient_id || 'Patient'} and committed ${res.sync_summary?.records_ingested || 1} record(s) to SQLite.`
      });
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err.message || 'Failed to link and sync scan.' });
    } finally {
      setLinkingScan(false);
    }
  };

  const loadUploads = async (autoInspectLatest: boolean = false) => {
    if (currentRole === 'Patient') return;
    try {
      const data = await api.uploads.list();
      setUploads(data);
      if (autoInspectLatest && data.length > 0 && !selectedFilePreview) {
        inspectFile(data[0]);
      }
    } catch (err) {
      console.error('Failed to load uploads:', err);
    }
  };

  useEffect(() => {
    if (currentRole !== 'Patient') {
      loadUploads(true);
    }
  }, [currentRole]);

  const handleFileUpload = async (file: File) => {
    if (!canUpload) {
      setStatusMessage({ type: 'error', text: `Role '${currentRole}' does not have permission to upload files.` });
      return;
    }
    setUploading(true);
    setStatusMessage(null);
    try {
      const result = await api.uploads.uploadFile(
        file,
        selectedDepartment,
        autoSyncOnUpload,
        targetPatientId || undefined
      );
      const instantDetails = result.sync_summary?.patient_details || [];
      if (instantDetails.length > 0) {
        setLastImpactPatients(instantDetails);
      }
      // Populate right-hand side Patient & Uploader panel immediately without waiting for re-OCR
      setSelectedFilePreview(result);
      setLinkTargetPatientId(result.patient_id_matched || '');
      setLinkPatientName(result.matched_patient_name || '');
      setLinkClinicalNotes('');
      setNormalizedDetails({
        file_id: result.id,
        filename: result.original_filename,
        file_type: result.file_type,
        department: result.source_department,
        matched_patient_id: result.patient_id_matched,
        uploaded_by_name: result.uploaded_by_name,
        uploaded_by_username: result.uploaded_by_username,
        uploaded_by_role: result.uploaded_by_role,
        uploaded_at: result.uploaded_at,
        normalized_text: result.extracted_text || '',
        structured_records: [],
        patient_details: instantDetails,
      });

      const inserted = result.sync_summary?.records_inserted ?? result.record_count;
      const patientsCount = result.sync_summary?.patients_affected?.length ?? (result.patient_id_matched ? 1 : 0);
      const patientLabel = result.patient_id_matched
        ? `${result.patient_id_matched}${result.matched_patient_name ? ` — ${result.matched_patient_name}` : ''}`
        : `${patientsCount || 1} patient(s)`;
      setStatusMessage({
        type: 'success',
        text: `"${file.name}" automated & committed to SQLite: ${inserted} record(s) across ${patientsCount || 1} patient(s) (${patientLabel}).`
      });
      await refreshLiveDbState();
      if (instantDetails.length === 0) {
        inspectFile(result);
      }
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: err.message || 'Upload failed.'
      });
    } finally {
      setUploading(false);
    }
  };

  const handleIngestText = async () => {
    if (!rawReportText.trim() || !canUpload) return;
    setUploading(true);
    setStatusMessage(null);
    try {
      const res = await api.uploads.ingestText({
        text: rawReportText,
        department: selectedDepartment,
        filename: reportLabel.trim() || 'Digitalized_Report.txt',
        target_patient_id: targetPatientId || undefined,
      });
      const instantDetails = res.sync_summary?.patient_details || [];
      if (instantDetails.length > 0) {
        setLastImpactPatients(instantDetails);
      }
      if (res.uploaded_file) {
        setSelectedFilePreview(res.uploaded_file);
        setLinkTargetPatientId(res.uploaded_file.patient_id_matched || '');
        setLinkPatientName(res.uploaded_file.matched_patient_name || '');
        setNormalizedDetails({
          file_id: res.uploaded_file.id,
          filename: res.uploaded_file.original_filename,
          file_type: res.uploaded_file.file_type,
          department: res.uploaded_file.source_department,
          matched_patient_id: res.uploaded_file.patient_id_matched,
          uploaded_by_name: res.uploaded_file.uploaded_by_name,
          uploaded_by_role: res.uploaded_file.uploaded_by_role,
          uploaded_at: res.uploaded_file.uploaded_at,
          normalized_text: res.normalized_text || '',
          structured_records: [],
          patient_details: instantDetails,
        });
      }
      const impacted = instantDetails[0];
      setStatusMessage({
        type: 'success',
        text: `Automated Sync Complete! Inserted/Updated ${res.sync_summary.records_ingested} clinical record(s) across ${res.sync_summary.departments_affected.join(', ')} for ${res.matched_patient_id}${impacted?.full_name ? ` — ${impacted.full_name}` : ''}.`
      });
      setRawReportText('');
      await refreshLiveDbState();
      if (!res.uploaded_file && res.uploaded_file_id) {
        const latest = (await api.uploads.list()).find(u => u.id === res.uploaded_file_id);
        if (latest) inspectFile(latest);
      }
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: err.message || 'Failed to parse digitalized report text.'
      });
    } finally {
      setUploading(false);
    }
  };

  const inspectFile = async (file: UploadedFile) => {
    setSelectedFilePreview(file);
    setLinkTargetPatientId(file.patient_id_matched || '');
    setLinkPatientName(file.matched_patient_name || '');
    setLinkClinicalNotes('');
    try {
      const norm = await api.uploads.getNormalizedText(file.id);
      setNormalizedDetails(norm);
      if (norm?.patient_details) {
        setLastImpactPatients(norm.patient_details);
      }
    } catch {
      setNormalizedDetails(null);
    }
  };

  const handleSyncFile = async (fileId: number) => {
    if (!canUpload) return;
    try {
      const res = await api.uploads.autoSyncFile(fileId);
      if (res.patient_details) {
        setLastImpactPatients(res.patient_details);
      }
      setStatusMessage({
        type: 'success',
        text: `Automated Main DB sync completed! Committed ${res.records_ingested} record(s) across ${res.departments_affected?.join(', ') || 'General'}${res.patients_affected?.length ? ` for ${res.patients_affected.join(', ')}` : ''}.`
      });
      await refreshLiveDbState();
      if (selectedFilePreview?.id === fileId) {
        const refreshed = (await api.uploads.list()).find(u => u.id === fileId);
        inspectFile(refreshed || { ...selectedFilePreview, validation_status: 'Synced & Reconciled' });
      }
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: 'Sync error: ' + err.message });
    }
  };

  const handleSyncAll = async () => {
    if (!canFullSync) {
      setStatusMessage({ type: 'error', text: `Role '${currentRole}' cannot run Full Automated Database Sync (requires Administrator or Doctor).` });
      return;
    }
    setSyncingAll(true);
    try {
      const res = await api.uploads.autoSyncAll();
      setStatusMessage({
        type: 'success',
        text: `Full Automated Database Sync Complete! Committed ${res.total_records_ingested} record(s) across ${res.files_synced ?? 0} file(s) and reconciled ${res.patients_reconciled?.length ?? 0} patient(s).`
      });
      await refreshLiveDbState();
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: 'Full sync failed: ' + err.message });
    } finally {
      setSyncingAll(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  };

  const departments = permissions?.allowed_departments?.length
    ? permissions.allowed_departments
    : [
        'Registration',
        'Laboratory',
        'Pharmacy',
        'Radiology',
        'Nursing',
        'Inpatient',
        'Appointments',
        'Billing',
        'General'
      ];

  const getFormatBadge = (ext: string) => {
    const e = ext.toLowerCase();
    if (['csv', 'xlsx', 'xls', 'json'].includes(e)) {
      return <span className="badge badge-info">{ext.toUpperCase()}</span>;
    } else if (e === 'zip') {
      return <span className="badge badge-info">ZIP BUNDLE</span>;
    } else if (['jpg', 'jpeg', 'png', 'tiff', 'webp'].includes(e)) {
      return <span className="badge badge-warning">IMAGE (OCR)</span>;
    } else if (['pdf', 'txt'].includes(e)) {
      return <span className="badge badge-success">{e === 'pdf' ? 'PDF NORMALIZED' : 'TEXT / OCR'}</span>;
    }
    return <span className="badge badge-neutral">{ext.toUpperCase()}</span>;
  };

  if (!canUpload) {
    return (
      <div style={{ padding: '24px', maxWidth: '900px', margin: '0 auto' }}>
        <div className="card" style={{ padding: '28px', textAlign: 'center', borderColor: '#FECACA', backgroundColor: '#FEF2F2' }}>
          <div style={{ display: 'inline-flex', padding: '12px', borderRadius: '50%', backgroundColor: '#FEE2E2', color: '#B91C1C', marginBottom: '12px' }}>
            <Lock size={24} />
          </div>
          <h2 style={{ fontSize: '18px', fontWeight: 700, color: '#991B1B' }}>
            Uploads &amp; DB Sync Restricted (Read-Only Role: {currentRole})
          </h2>
          <p style={{ fontSize: '13px', color: '#7F1D1D', marginTop: '6px' }}>
            {permissions?.description || 'Patients have read-only access to their own Unified Health Record and physician-approved summaries.'}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div style={{ padding: '24px', maxWidth: '1300px', margin: '0 auto' }}>
      {/* Title & Automated Database Sync Hub Header */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: '14px',
        flexWrap: 'wrap',
        gap: '10px'
      }}>
        <div>
          <h2 style={{ fontSize: '20px', fontWeight: 700, color: 'var(--primary-navy)' }}>
            Hospital Database Ingestion &amp; Automated Synchronization
          </h2>
          <p style={{ fontSize: '13px', color: 'var(--secondary-text)', marginTop: '2px' }}>
            Upload hospital reports (PDF, ZIP, CSV, Excel, JSON, Images) or paste digitalized text to auto-update SQLite records and clinical alerts.
          </p>
        </div>

        {canFullSync && (
          <button
            onClick={handleSyncAll}
            disabled={syncingAll}
            className="btn-primary"
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              backgroundColor: '#059669',
              borderColor: '#047857'
            }}
          >
            <Zap size={16} />
            <span>{syncingAll ? 'Reconciling System...' : 'Full Automated Database Sync'}</span>
          </button>
        )}
      </div>

      {/* Active RBAC Policy Banner */}
      {permissions && (
        <div style={{
          padding: '10px 14px',
          borderRadius: 'var(--radius-sm)',
          marginBottom: '14px',
          backgroundColor: '#EFF6FF',
          border: '1px solid #BFDBFE',
          fontSize: '12px',
          color: '#1E40AF',
          display: 'flex',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '8px'
        }}>
          <span>
            <strong>RBAC Active ({permissions.role}):</strong> {permissions.description}
          </span>
          <span>
            <strong>Permitted Formats:</strong> {permissions.allowed_extensions.join(', ')}
          </span>
        </div>
      )}

      {statusMessage && (
        <div style={{
          padding: '12px 16px',
          borderRadius: 'var(--radius-sm)',
          marginBottom: '16px',
          backgroundColor: statusMessage.type === 'success' ? '#ECFDF5' : '#FEF2F2',
          color: statusMessage.type === 'success' ? '#065F46' : '#991B1B',
          border: `1px solid ${statusMessage.type === 'success' ? '#A7F3D0' : '#FECACA'}`,
          fontSize: '13px',
          display: 'flex',
          alignItems: 'center',
          gap: '8px'
        }}>
          {statusMessage.type === 'success' ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {/* Upload & Digitalized Text Automation Card */}
      <div className="card" style={{ marginBottom: '20px', backgroundColor: '#FBFCFE' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px', flexWrap: 'wrap', gap: '12px' }}>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              onClick={() => setIngestMode('file')}
              className={ingestMode === 'file' ? 'btn-primary' : 'btn-secondary'}
              style={{ padding: '7px 14px', fontSize: '12.5px' }}
            >
              <UploadCloud size={15} />
              <span>Upload Report File</span>
            </button>
            <button
              type="button"
              onClick={() => setIngestMode('text')}
              className={ingestMode === 'text' ? 'btn-primary' : 'btn-secondary'}
              style={{ padding: '7px 14px', fontSize: '12.5px' }}
            >
              <ClipboardPaste size={15} />
              <span>Paste Digitalized Report Text</span>
            </button>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            {ingestMode === 'file' && (
              <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12.5px', fontWeight: 600, color: 'var(--primary-navy)', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={autoSyncOnUpload}
                  onChange={(e) => setAutoSyncOnUpload(e.target.checked)}
                  style={{ width: '16px', height: '16px', cursor: 'pointer' }}
                />
                <span>Auto-Sync to Database</span>
              </label>
            )}

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--primary-text)' }}>
                Department:
              </label>
              <select
                value={selectedDepartment}
                onChange={(e) => setSelectedDepartment(e.target.value)}
                style={{
                  padding: '5px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '12.5px',
                  fontWeight: 600
                }}
              >
                {departments.map(d => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--primary-text)' }}>
                Target Patient:
              </label>
              <select
                value={targetPatientId}
                onChange={(e) => setTargetPatientId(e.target.value)}
                style={{
                  padding: '5px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '12.5px',
                  fontWeight: 600,
                  maxWidth: '240px'
                }}
              >
                <option value="">Auto-Detect / Create New</option>
                {patientsList.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.id} — {p.full_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {ingestMode === 'file' ? (
          <div
            onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            style={{
              border: `2px dashed ${isDragging ? 'var(--primary-teal)' : 'var(--border)'}`,
              borderRadius: 'var(--radius-md)',
              padding: '30px 20px',
              textAlign: 'center',
              backgroundColor: isDragging ? '#F0F9F8' : '#FFFFFF',
              cursor: 'pointer',
              transition: 'all 0.2s ease-in-out'
            }}
          >
            <input
              type="file"
              accept={permissions?.allowed_extensions?.length ? permissions.allowed_extensions.join(',') : undefined}
              ref={fileInputRef}
              onChange={(e) => {
                if (e.target.files && e.target.files.length > 0) {
                  handleFileUpload(e.target.files[0]);
                  e.target.value = '';
                }
              }}
              style={{ display: 'none' }}
            />

            <div style={{
              width: '42px',
              height: '42px',
              borderRadius: '50%',
              backgroundColor: '#EBF5F4',
              color: 'var(--primary-teal)',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginBottom: '8px'
            }}>
              <UploadCloud size={22} />
            </div>

            <div style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
              {uploading ? 'Normalizing Text & Updating Database...' : 'Click to Upload or Drag Hospital File Here'}
            </div>

            <div style={{ fontSize: '11.5px', color: 'var(--secondary-text)', marginTop: '4px' }}>
              Supported: <strong>PDF, ZIP Archives, CSV, JSON, Excel (.xlsx), Images (JPG/PNG OCR), TXT</strong>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <input
                type="text"
                value={reportLabel}
                onChange={(e) => setReportLabel(e.target.value)}
                placeholder="Source label (e.g. Lab_Order_2026.txt)"
                style={{
                  padding: '6px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '12.5px',
                  width: '280px'
                }}
              />
              <button
                type="button"
                onClick={() => setRawReportText(SAMPLE_DIGITALIZED_REPORT)}
                className="btn-secondary"
                style={{ fontSize: '12px', padding: '6px 12px' }}
              >
                <FileText size={13} />
                <span>Load Sample Hospital Report</span>
              </button>
            </div>

            <textarea
              rows={7}
              value={rawReportText}
              onChange={(e) => setRawReportText(e.target.value)}
              placeholder="Paste text copied from any LIMS lab PDF, Radiology X-Ray/MRI viewer, or EMR intake form (Patient Name, UHID/Patient Id, Labs, Findings, Impression)..."
              style={{
                width: '100%',
                padding: '10px 12px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border)',
                fontFamily: 'monospace',
                fontSize: '12.5px',
                lineHeight: 1.5
              }}
            />

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button
                type="button"
                onClick={handleIngestText}
                disabled={uploading || !rawReportText.trim()}
                className="btn-primary"
                style={{ backgroundColor: '#059669', borderColor: '#047857' }}
              >
                <Zap size={15} />
                <span>{uploading ? 'Extracting & Reconciling...' : 'Normalize & Auto-Sync to Database'}</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Main Grid: Upload History (Left) & Side Patient / Uploader Details Panel (Right) */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.15fr 1fr', gap: '20px', alignItems: 'start' }}>
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
            <h3 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
              Ingested Files ({uploads.length})
            </h3>
            <button onClick={() => loadUploads(false)} className="btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
              <RefreshCw size={14} />
              <span>Refresh</span>
            </button>
          </div>

          <div className="table-container">
            <table>
              <thead>
                <tr>
                  <th>Original File &amp; Uploader</th>
                  <th>Dept / Format</th>
                  <th>Status</th>
                  <th>Matched Patient</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {uploads.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: '24px', color: 'var(--secondary-text)' }}>
                      No files uploaded yet. Upload a hospital report or paste digitalized text above.
                    </td>
                  </tr>
                ) : (
                  uploads.map((file) => (
                    <tr
                      key={file.id}
                      style={{
                        backgroundColor: selectedFilePreview?.id === file.id ? '#F0FDF4' : 'transparent',
                        cursor: 'pointer'
                      }}
                      onClick={() => inspectFile(file)}
                    >
                      <td>
                        <div style={{ fontWeight: 600, color: 'var(--primary-navy)' }}>{file.original_filename}</div>
                        <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '2px' }}>
                          By: <strong>{file.uploaded_by_name || 'Clinical Staff'}</strong>{file.uploaded_by_role ? ` (${file.uploaded_by_role})` : ''}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontSize: '12px', fontWeight: 600, marginBottom: '3px' }}>{file.source_department || 'General'}</div>
                        {getFormatBadge(file.file_type)}
                      </td>
                      <td>
                        <span className={`badge ${
                          file.validation_status.includes('Synced') ? 'badge-success' :
                          file.extraction_status === 'Extracted' ? 'badge-info' :
                          'badge-warning'
                        }`}>
                          {file.validation_status || file.extraction_status}
                        </span>
                      </td>
                      <td>
                        {file.patient_id_matched ? (
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap' }}>
                              <span className="badge badge-info">{file.patient_id_matched}</span>
                              {file.matched_patient_name && (
                                <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                                  {file.matched_patient_name}
                                </span>
                              )}
                            </div>
                            <span style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>
                              {file.matched_patient_age ? `${file.matched_patient_age}y` : ''}{file.matched_patient_gender ? ` ${file.matched_patient_gender}` : ''}{(file.matched_patient_age || file.matched_patient_gender) ? ' • ' : ''}{file.record_count} rec
                            </span>
                          </div>
                        ) : (
                          <span style={{ fontSize: '11.5px', color: 'var(--secondary-text)' }}>
                            {file.record_count > 1 ? `Multi-Record (${file.record_count})` : 'Unlinked Scan (Review)'}
                          </span>
                        )}
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: '6px' }}>
                          <button
                            onClick={(e) => { e.stopPropagation(); inspectFile(file); }}
                            className="btn-secondary"
                            style={{ padding: '3px 8px', fontSize: '11px' }}
                            title="Inspect Patient & Uploader Details"
                          >
                            <Eye size={12} />
                            <span>View</span>
                          </button>
                          <button
                            onClick={(e) => { e.stopPropagation(); handleSyncFile(file.id); }}
                            className="btn-primary"
                            style={{ padding: '3px 8px', fontSize: '11px', backgroundColor: '#059669', borderColor: '#047857' }}
                            title="Automated Database Update"
                          >
                            <Zap size={12} />
                            <span>Sync</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right Side Panel: Automated Patient Details & Uploader Inspector */}
        {selectedFilePreview ? (
          <div className="card" style={{ position: 'sticky', top: '80px' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px', borderBottom: '1px solid var(--border)', paddingBottom: '8px' }}>
              <div>
                <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                  {selectedFilePreview.original_filename}
                </h4>
                <div style={{ fontSize: '11.5px', color: 'var(--secondary-text)' }}>
                  Department: {selectedFilePreview.source_department} • Size: {(selectedFilePreview.file_size / 1024).toFixed(1)} KB
                </div>
              </div>
              <div style={{ display: 'flex', gap: '6px' }}>
                <button
                  onClick={() => handleSyncFile(selectedFilePreview.id)}
                  className="btn-primary"
                  style={{ padding: '4px 10px', fontSize: '11.5px', backgroundColor: '#059669' }}
                >
                  <Zap size={12} />
                  <span>Sync to DB</span>
                </button>
                <button
                  onClick={() => { setSelectedFilePreview(null); setNormalizedDetails(null); }}
                  className="btn-secondary"
                  style={{ padding: '4px 8px', fontSize: '11px' }}
                >
                  Close
                </button>
              </div>
            </div>

            {/* Who Uploaded This Document */}
            <div style={{
              padding: '9px 12px',
              backgroundColor: '#EFF6FF',
              border: '1px solid #BFDBFE',
              borderRadius: 'var(--radius-sm)',
              marginBottom: '12px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '6px',
              fontSize: '12px'
            }}>
              <div>
                <span style={{ color: '#1E40AF', fontWeight: 700 }}>Uploaded By: </span>
                <strong style={{ color: 'var(--primary-navy)' }}>
                  {normalizedDetails?.uploaded_by_name || selectedFilePreview.uploaded_by_name || 'Authenticated Staff'}
                </strong>
                {(normalizedDetails?.uploaded_by_role || selectedFilePreview.uploaded_by_role) && (
                  <span style={{ color: '#1E40AF', fontWeight: 600 }}>
                    {' '}({normalizedDetails?.uploaded_by_role || selectedFilePreview.uploaded_by_role})
                  </span>
                )}
              </div>
              <span style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>
                {new Date(selectedFilePreview.uploaded_at).toLocaleString()}
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', marginBottom: '12px' }}>
              <div style={{ padding: '8px', backgroundColor: '#F8FAFC', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <div style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>Extracted Records</div>
                <div style={{ fontSize: '15px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                  {selectedFilePreview.record_count}
                </div>
              </div>
              <div style={{ padding: '8px', backgroundColor: '#F8FAFC', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <div style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>Matched Patient</div>
                <div style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-teal)' }}>
                  {selectedFilePreview.patient_id_matched
                    ? `${selectedFilePreview.patient_id_matched}${selectedFilePreview.matched_patient_name ? ` — ${selectedFilePreview.matched_patient_name}` : ''}`
                    : selectedFilePreview.record_count > 1 ? 'Multi-Patient Batch' : 'Needs Patient Link'}
                </div>
                {(selectedFilePreview.matched_patient_age || selectedFilePreview.matched_patient_gender || selectedFilePreview.matched_patient_blood_group) && (
                  <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '2px' }}>
                    {selectedFilePreview.matched_patient_age ? `${selectedFilePreview.matched_patient_age} yrs` : ''} {selectedFilePreview.matched_patient_gender || ''} {selectedFilePreview.matched_patient_blood_group ? `• Blood: ${selectedFilePreview.matched_patient_blood_group}` : ''}
                  </div>
                )}
              </div>
            </div>

            {/* Live Main Database Patient Impact Cards */}
            {((normalizedDetails?.patient_details && normalizedDetails.patient_details.length > 0) || lastImpactPatients.length > 0) && (
              <div style={{ marginBottom: '14px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                  Matched Patient Details &amp; Main Database Sync:
                </div>
                {(normalizedDetails?.patient_details && normalizedDetails.patient_details.length > 0
                  ? normalizedDetails.patient_details
                  : lastImpactPatients
                ).map((pd: any) => (
                  <div
                    key={pd.patient_id}
                    style={{
                      padding: '10px 12px',
                      backgroundColor: '#F0FDF4',
                      border: '1px solid #86EFAC',
                      borderRadius: 'var(--radius-sm)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '6px'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        <span className="badge badge-info">{pd.patient_id}</span>
                        <strong style={{ fontSize: '13px', color: 'var(--primary-navy)' }}>{pd.full_name}</strong>
                        <span style={{ fontSize: '11.5px', color: 'var(--secondary-text)' }}>
                          {pd.age ?? '?'}y • {pd.gender || 'N/A'} • Blood: {pd.blood_group || 'Unknown'}
                        </span>
                      </div>
                      <div style={{ display: 'flex', gap: '5px', alignItems: 'center' }}>
                        <span className="badge badge-success">
                          {pd.is_new_patient ? 'New Patient Created' : 'Main DB Updated'}
                        </span>
                        <span style={{ fontSize: '11px', fontWeight: 700, color: '#047857' }}>
                          {pd.completeness_score}% Complete
                        </span>
                      </div>
                    </div>

                    <div style={{ fontSize: '11.5px', color: 'var(--primary-text)', display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
                      <span><strong>DOB:</strong> {pd.dob || 'N/A'}</span>
                      <span><strong>Phone:</strong> {pd.contact_phone || 'N/A'}</span>
                      <span><strong>Ref/Address:</strong> {pd.address || 'N/A'}</span>
                    </div>

                    <div style={{ fontSize: '11.5px', color: 'var(--primary-text)', display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
                      <span><strong>Allergies:</strong> {pd.allergies || 'None'}</span>
                      <span><strong>Conditions:</strong> {pd.chronic_conditions || 'None listed'}</span>
                      <span><strong>Open Alerts:</strong> {pd.open_alerts_count ?? 0}</span>
                    </div>

                    {pd.department_counts && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                        {Object.entries(pd.department_counts)
                          .filter(([, count]) => Number(count) > 0)
                          .map(([dept, count]) => (
                            <span
                              key={dept}
                              style={{
                                fontSize: '10.5px',
                                fontWeight: 600,
                                padding: '2px 6px',
                                borderRadius: '4px',
                                backgroundColor: '#FFFFFF',
                                border: '1px solid #BBF7D0',
                                color: '#166534'
                              }}
                            >
                              {dept}: {String(count)}
                            </span>
                          ))}
                      </div>
                    )}

                    {onOpenPatient && (
                      <div style={{ display: 'flex', gap: '8px', marginTop: '2px', flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          onClick={() => onOpenPatient(pd.patient_id, 'patients')}
                          className="btn-secondary"
                          style={{ padding: '4px 10px', fontSize: '11.5px' }}
                        >
                          View in Patient Records
                        </button>
                        <button
                          type="button"
                          onClick={() => onOpenPatient(pd.patient_id, 'hub')}
                          className="btn-primary"
                          style={{ padding: '4px 10px', fontSize: '11.5px' }}
                        >
                          Open in AI Workflow Hub -&gt;
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Inline Scan / Image-Only PDF Link-and-Sync Panel */}
            {(selectedFilePreview.record_count === 0 || !selectedFilePreview.patient_id_matched) && (
              <div style={{
                marginBottom: '14px',
                padding: '12px',
                backgroundColor: '#FFFBEB',
                border: '1px solid #FDE68A',
                borderRadius: 'var(--radius-sm)',
                display: 'flex',
                flexDirection: 'column',
                gap: '8px'
              }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: '#92400E' }}>
                  Attach Patient Details & Clinical Notes to Sync This Scan to Main Database:
                </div>
                <div style={{ fontSize: '11px', color: '#78350F' }}>
                  For image-only scans or unlinked uploads, choose an existing Patient ID (or enter a new Patient Name) and key findings to update Main Patient Records & Workflow Hub immediately.
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                  <div>
                    <label style={{ display: 'block', fontSize: '11px', fontWeight: 600, marginBottom: '3px', color: 'var(--primary-navy)' }}>
                      Existing Patient ID (optional)
                    </label>
                    <select
                      value={linkTargetPatientId}
                      onChange={(e) => setLinkTargetPatientId(e.target.value)}
                      className="input-field"
                      style={{ width: '100%', padding: '6px 8px', fontSize: '12px' }}
                    >
                      <option value="">-- Create / Auto-Match from Name --</option>
                      {patientsList.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.id} — {p.full_name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label style={{ display: 'block', fontSize: '11px', fontWeight: 600, marginBottom: '3px', color: 'var(--primary-navy)' }}>
                      Patient Name (if new / unlinked)
                    </label>
                    <input
                      type="text"
                      value={linkPatientName}
                      onChange={(e) => setLinkPatientName(e.target.value)}
                      placeholder="e.g. Mr. B. Krishna Rao"
                      className="input-field"
                      style={{ width: '100%', padding: '6px 8px', fontSize: '12px' }}
                    />
                  </div>
                </div>
                <textarea
                  value={linkClinicalNotes}
                  onChange={(e) => setLinkClinicalNotes(e.target.value)}
                  rows={3}
                  placeholder="Enter key findings / test values / impression from this report..."
                  className="input-field"
                  style={{ width: '100%', padding: '6px 8px', fontSize: '12px', fontFamily: 'monospace' }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <button
                    type="button"
                    onClick={handleLinkAndSync}
                    disabled={linkingScan}
                    className="btn-primary"
                    style={{ padding: '6px 14px', fontSize: '12px', backgroundColor: '#D97706', borderColor: '#B45309' }}
                  >
                    <Zap size={12} />
                    <span>{linkingScan ? 'Linking & Syncing...' : 'Link Patient & Sync to Main DB'}</span>
                  </button>
                </div>
              </div>
            )}

            <div>
              <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '4px' }}>
                Normalized Text View (Converted from PDF / Record):
              </div>
              <div style={{
                maxHeight: '320px',
                overflowY: 'auto',
                padding: '10px',
                backgroundColor: '#F8FAFC',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border)',
                fontFamily: 'monospace',
                fontSize: '11.5px',
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap',
                color: 'var(--primary-text)'
              }}>
                {normalizedDetails?.normalized_text || selectedFilePreview.extracted_text || 'No normalized text captured.'}
              </div>
            </div>
          </div>
        ) : (
          <div className="card" style={{ padding: '24px', textAlign: 'center', backgroundColor: '#F8FAFC', border: '1px dashed #CBD5E1' }}>
            <FileText size={28} color="var(--primary-teal)" style={{ marginBottom: '8px' }} />
            <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
              Automated Patient &amp; Uploader Side Panel
            </h4>
            <p style={{ fontSize: '12.5px', color: 'var(--secondary-text)', marginTop: '6px', lineHeight: 1.5 }}>
              Upload a report above (or click any row on the left) to automatically extract clinical fields, sync SQLite, and inspect the matched Patient Details and staff uploader right here.
            </p>
          </div>
        )}
      </div>
    </div>
  );
};
