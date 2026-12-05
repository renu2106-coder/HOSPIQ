import React, { useState, useEffect } from 'react';
import { api } from '../services/api';
import type { Patient, ClinicalDocument, ValidationResult, UnifiedPatientRecord } from '../types';
import { ClinicalReportViewer } from '../components/ClinicalReportViewer';
import {
  EmergencyBreakGlassModal,
  EMS_ALLOWED_DOC_TYPES,
  BreakGlassSubmitPayload,
} from '../components/EmergencyBreakGlassModal';
import { stripReportMarkdown } from '../utils/formatClinicalReport';
import {
  Play, CheckCircle2, AlertTriangle, XCircle, FileText,
  Clock, ShieldCheck, Check, Edit3, X, Globe, Share2, Download,
  Search, User, Activity, RefreshCw, Lock
} from 'lucide-react';

interface AgenticHubPageProps {
  currentRole: string;
  initialPatientId?: string | null;
  patientIdScoped?: string | null;
  dbRevision?: number;
  onDatabaseSynced?: () => void;
}

export const AgenticHubPage: React.FC<AgenticHubPageProps> = ({
  currentRole,
  initialPatientId,
  patientIdScoped,
  dbRevision = 0,
  onDatabaseSynced,
}) => {
  const isPatient = currentRole === 'Patient';
  const isParamedic = currentRole === 'Paramedic';
  const effectiveInitialPid = isPatient ? (patientIdScoped || 'P001') : (initialPatientId || 'P001');
  const [patients, setPatients] = useState<Patient[]>([]);
  const [selectedPatientId, setSelectedPatientId] = useState(effectiveInitialPid);
  const [approvedPatientDocs, setApprovedPatientDocs] = useState<ClinicalDocument[]>([]);
  const [selectedTask, setSelectedTask] = useState(
    currentRole === 'Paramedic' ? 'Prepare Clinical Summary' : 'Prepare Discharge Summary'
  );
  const [searchQuery, setSearchQuery] = useState(initialPatientId || '');
  const [searchResults, setSearchResults] = useState<Patient[]>([]);
  const [searchingPatients, setSearchingPatients] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [searchMessage, setSearchMessage] = useState<string | null>(null);
  const [selectedUnified, setSelectedUnified] = useState<UnifiedPatientRecord | null>(null);
  const [selectedBundle, setSelectedBundle] = useState<any | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);

  const loadSelectedPatientDetails = async (pid: string) => {
    if (!pid) return;
    setDetailsLoading(true);
    try {
      const [unifiedRes, bundleRes] = await Promise.all([
        api.patients.getUnified(pid).catch(() => null),
        api.records.getPatientRecords(pid).catch(() => null),
      ]);
      setSelectedUnified(unifiedRes);
      setSelectedBundle(bundleRes);
    } finally {
      setDetailsLoading(false);
    }
  };

  useEffect(() => {
    if (isPatient && patientIdScoped) {
      setSelectedPatientId(patientIdScoped);
      return;
    }
    if (initialPatientId) {
      setSelectedPatientId(initialPatientId);
      setSearchQuery(initialPatientId);
    }
  }, [initialPatientId, isPatient, patientIdScoped]);

  useEffect(() => {
    if (selectedPatientId) {
      loadSelectedPatientDetails(selectedPatientId);
    }
    if (isPatient) {
      api.documents.list(selectedPatientId || undefined).then(setApprovedPatientDocs).catch(() => setApprovedPatientDocs([]));
    }
  }, [selectedPatientId, dbRevision, isPatient]);

  const handlePatientSearch = async (overrideQuery?: string) => {
    const q = (overrideQuery !== undefined ? overrideQuery : searchQuery).trim();
    setSearchingPatients(true);
    setHasSearched(true);
    setSearchMessage(null);
    try {
      const matches = await api.patients.list(q || undefined);
      setSearchResults(matches);
      setPatients((prev) => {
        if (!q) return matches;
        const map = new Map(prev.map((p) => [p.id, p]));
        matches.forEach((m) => map.set(m.id, m));
        return Array.from(map.values());
      });
      if (matches.length === 0) {
        setSearchMessage(`No patient found matching "${q}". Check Patient ID, UHID, or Name.`);
      } else {
        const exact = matches.find((p) => p.id.toLowerCase() === q.toLowerCase());
        if (exact) {
          setSelectedPatientId(exact.id);
          setSearchMessage(`Loaded database details for ${exact.id} — ${exact.full_name}.`);
        } else if (matches.length === 1) {
          setSelectedPatientId(matches[0].id);
          setSearchMessage(`Matched ${matches[0].id} — ${matches[0].full_name}. Details loaded below.`);
        } else {
          setSearchMessage(`Found ${matches.length} patients${q ? ` matching "${q}"` : ''}. Click a patient to view details & select.`);
        }
      }
    } catch (err: any) {
      setSearchMessage(err.message || 'Patient search failed');
    } finally {
      setSearchingPatients(false);
    }
  };
  const [language, setLanguage] = useState('English');
  const [isRunning, setIsRunning] = useState(false);
  const [activityStep, setActivityStep] = useState<number>(0);
  const [generatedDoc, setGeneratedDoc] = useState<ClinicalDocument | null>(null);
  const [validationScorecard, setValidationScorecard] = useState<ValidationResult | null>(null);
  const [isEditing, setIsEditing] = useState(false);
  const [editedContent, setEditedContent] = useState('');
  const [reviewStatus, setReviewStatus] = useState<string>('REVIEW REQUIRED');
  const [showBreakGlassModal, setShowBreakGlassModal] = useState(false);
  const [breakGlassSubmitting, setBreakGlassSubmitting] = useState(false);
  const [fhirData, setFhirData] = useState<any | null>(null);
  const [showFhirModal, setShowFhirModal] = useState(false);

  const isDoctor = currentRole === 'Doctor';
  const canEdit = isDoctor || isParamedic;
  const canGenerateAgentDocs = ['Doctor', 'Paramedic', 'Hospital Administrator'].includes(currentRole);

  const allTaskOptions = [
    { id: 'Prepare Clinical Summary', docType: 'Clinical Summary' },
    { id: 'Generate Laboratory Summary', docType: 'Laboratory Summary' },
    { id: 'Prepare Discharge Summary', docType: 'Discharge Summary' },
    { id: 'Generate Patient Education Summary', docType: 'Patient Education Summary' },
    { id: 'Generate Medication Explanation', docType: 'Medication Explanation' },
    { id: 'Generate Patient Timeline', docType: 'Patient Timeline' }
  ];
  const taskOptions = isParamedic
    ? allTaskOptions.filter((t) => EMS_ALLOWED_DOC_TYPES.includes(t.docType))
    : allTaskOptions;

  const isGeneratedApproved =
    reviewStatus.includes('APPROVED') || generatedDoc?.validation_status === 'Approved';
  const isGeneratedEmergency = Boolean(generatedDoc?.doctor_notes?.includes('[EMERGENCY DIRECT ISSUE'));
  const isGeneratedCosigned = Boolean(
    generatedDoc?.doctor_notes?.includes('[PHYSICIAN CO-SIGNED') ||
      generatedDoc?.doctor_notes?.includes('DOCTOR CO-SIGNED')
  );
  const isGeneratedEmsAllowed = Boolean(
    generatedDoc && EMS_ALLOWED_DOC_TYPES.includes(generatedDoc.doc_type)
  );
  const canModifyGenerated = Boolean(
    generatedDoc &&
      !isGeneratedApproved &&
      (isDoctor || (isParamedic && isGeneratedEmsAllowed))
  );
  const canParamedicBreakGlassHub = Boolean(
    isParamedic && generatedDoc && !isGeneratedApproved && isGeneratedEmsAllowed
  );

  useEffect(() => {
    api.patients.list().then(data => {
      setPatients(data);
      if (data.length > 0 && !data.some(p => p.id === selectedPatientId)) {
        setSelectedPatientId(data[0].id);
      }
    }).catch(console.error);
  }, [dbRevision]);

  const handleRunAgent = async () => {
    setIsRunning(true);
    setActivityStep(1);
    setGeneratedDoc(null);
    setValidationScorecard(null);
    setIsEditing(false);

    try {
      // Step 1: Patient identified
      await new Promise(r => setTimeout(r, 200));
      setActivityStep(2);

      // Step 2: Patient record retrieved
      await new Promise(r => setTimeout(r, 250));
      setActivityStep(3);

      // Step 3: Lab data retrieved
      await new Promise(r => setTimeout(r, 250));
      setActivityStep(4);

      // Step 4: Medication data retrieved
      await new Promise(r => setTimeout(r, 200));
      setActivityStep(5);

      // Step 5: Clinical notes retrieved
      await new Promise(r => setTimeout(r, 200));
      setActivityStep(6);

      const targetTask = taskOptions.find(t => t.id === selectedTask) || taskOptions[0];
      const promptInstruction = targetTask.docType === 'Patient Education Summary'
        ? `Generate patient education in ${language}`
        : 'Generate complete structured document based on verified database records.';

      const doc = await api.documents.generate({
        patient_id: selectedPatientId,
        doc_type: targetTask.docType,
        natural_language_request: promptInstruction
      });

      // Step 6: Draft generated
      setActivityStep(7);

      // Fetch validation result
      const valResults = await api.validation.getValidationResults(doc.id);
      if (valResults && valResults.length > 0) {
        setValidationScorecard(valResults[0]);
      }

      setGeneratedDoc(doc);
      setEditedContent(stripReportMarkdown(doc.content));
      setReviewStatus(doc.validation_status === 'Approved' ? 'APPROVED' : 'REVIEW REQUIRED');
      onDatabaseSynced?.();
    } catch (err: any) {
      alert('Agent execution failed: ' + err.message);
    } finally {
      setIsRunning(false);
    }
  };

  const handleApprove = async () => {
    if (!generatedDoc || !isDoctor) return;
    try {
      const res = await api.documents.review(generatedDoc.id, {
        action: 'APPROVE',
        doctor_notes: 'Physician attestation verified against unified patient record.'
      });
      setGeneratedDoc(res);
      setReviewStatus('APPROVED');
      onDatabaseSynced?.();
      alert('Document formally APPROVED and signed into the patient health record!');
    } catch (err: any) {
      alert('Approval error: ' + err.message);
    }
  };

  const handleDoctorCosign = async () => {
    if (!generatedDoc || !isDoctor) return;
    try {
      const res = await api.documents.review(generatedDoc.id, {
        action: 'COSIGN_EMERGENCY',
        doctor_notes: 'Physician verified and co-signed EMS Break-Glass record in Workflow Hub.'
      });
      setGeneratedDoc(res);
      setReviewStatus('APPROVED (PHYSICIAN CO-SIGNED)');
      onDatabaseSynced?.();
      alert('Emergency Break-Glass document co-signed and verified!');
    } catch (err: any) {
      alert('Co-sign error: ' + err.message);
    }
  };

  const handleReject = async () => {
    if (!generatedDoc || !isDoctor) return;
    try {
      const res = await api.documents.review(generatedDoc.id, {
        action: 'REJECT',
        doctor_notes: 'Rejected during human review for clinical revisions.'
      });
      setGeneratedDoc(res);
      setReviewStatus('REJECTED');
      onDatabaseSynced?.();
      alert('Document marked as REJECTED. Revision requested.');
    } catch (err: any) {
      alert('Rejection error: ' + err.message);
    }
  };

  const handleSaveEdit = async () => {
    if (!generatedDoc || !canModifyGenerated) return;
    try {
      const res = await api.documents.edit(generatedDoc.id, {
        content: editedContent,
        change_summary: isParamedic ? 'Paramedic field handover revision staged for Doctor review.' : 'Physician modified clinical draft before final approval.'
      });
      setGeneratedDoc(res);
      setEditedContent(stripReportMarkdown(res.content));
      setIsEditing(false);
      onDatabaseSynced?.();
      alert('Document revisions saved and staged cleanly for review!');
    } catch (err: any) {
      alert('Edit save error: ' + err.message);
    }
  };

  const handleEmergencyConfirm = async (payload: BreakGlassSubmitPayload) => {
    if (!generatedDoc || !isParamedic) return;
    setBreakGlassSubmitting(true);
    try {
      const res = await api.documents.review(generatedDoc.id, {
        action: 'APPROVE',
        is_emergency: true,
        emergency_category: payload.emergency_category,
        emergency_override_reason: payload.emergency_override_reason,
        patient_id_confirm: payload.patient_id_confirm,
        emergency_pin: payload.emergency_pin,
        field_vitals: payload.field_vitals,
      });
      setShowBreakGlassModal(false);
      setGeneratedDoc(res);
      setReviewStatus('APPROVED (BREAK-GLASS EMERGENCY • CO-SIGN PENDING)');
      onDatabaseSynced?.();
    } finally {
      setBreakGlassSubmitting(false);
    }
  };

  const handleExportFhir = async () => {
    try {
      const fhir = await api.patients.getFHIR(selectedPatientId);
      setFhirData(fhir);
      setShowFhirModal(true);
    } catch (err: any) {
      alert('FHIR export error: ' + err.message);
    }
  };

  const selectedPatient = patients.find(p => p.id === selectedPatientId);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '1100px', margin: '0 auto' }}>
      {/* Title & Document Context Banner */}
      <div style={{
        padding: '20px 24px',
        backgroundColor: 'var(--primary-navy)',
        color: '#FFFFFF',
        borderRadius: 'var(--radius-md)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center'
      }}>
        <div>
          <h1 style={{ fontSize: '22px', fontWeight: 800, marginTop: '2px' }}>
            Agentic Hospital Information Management System
          </h1>
          <p style={{ fontSize: '13px', color: '#94A3B8', marginTop: '4px' }}>
            Designing a Multi-Agent AI System for Healthcare Data Integration, Documentation, and Validation
          </p>
        </div>
        <div style={{ display: 'flex', gap: '10px' }}>
          <button
            onClick={handleExportFhir}
            className="hospiq-btn-outline"
            style={{
              borderColor: 'var(--soft-teal)',
              color: 'var(--soft-teal)',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12.5px'
            }}
          >
            <Share2 size={15} />
            <span>Export FHIR JSON</span>
          </button>
        </div>
      </div>

      {/* Main Agent Workflow Card */}
      <div className="hospiq-card" style={{ padding: '24px' }}>
        {/* Patient Lookup & Live Main Database Details Preview */}
        <div style={{
          padding: '16px',
          backgroundColor: '#f8fafc',
          border: '1px solid #cbd5e1',
          borderRadius: '10px',
          marginBottom: '20px',
          display: 'flex',
          flexDirection: 'column',
          gap: '14px'
        }}>
          {!isPatient && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'flex-end' }}>
            <div style={{ flex: '1 1 280px' }}>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '6px' }}>
                Search Patient from Main Database (Enter Patient ID, Hospital UHID, or Name):
              </label>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <div style={{ position: 'relative', flex: 1 }}>
                  <Search size={15} style={{ position: 'absolute', left: '11px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handlePatientSearch();
                      }
                    }}
                    placeholder="e.g. P001, P017, 265120001020, or Harish..."
                    className="hospiq-input"
                    style={{ width: '100%', padding: '9px 12px 9px 34px', fontSize: '13.5px', fontWeight: 600 }}
                  />
                </div>
                <button
                  type="button"
                  onClick={() => handlePatientSearch()}
                  disabled={searchingPatients}
                  className="hospiq-btn-primary"
                  style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '9px 16px', fontSize: '13px', whiteSpace: 'nowrap' }}
                >
                  <Search size={14} />
                  {searchingPatients ? 'Searching...' : 'Search'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery('');
                    handlePatientSearch('');
                  }}
                  disabled={searchingPatients}
                  className="hospiq-btn-secondary"
                  style={{ display: 'flex', alignItems: 'center', gap: '5px', padding: '9px 12px', fontSize: '12.5px', whiteSpace: 'nowrap' }}
                >
                  <RefreshCw size={13} />
                  Show All
                </button>
              </div>
            </div>
          </div>
          )}

          {searchMessage && (
            <div style={{
              fontSize: '12px',
              fontWeight: 600,
              color: searchResults.length === 0 && hasSearched ? '#b91c1c' : '#0369a1',
              backgroundColor: searchResults.length === 0 && hasSearched ? '#fef2f2' : '#e0f2fe',
              border: `1px solid ${searchResults.length === 0 && hasSearched ? '#fecaca' : '#bae6fd'}`,
              borderRadius: '6px',
              padding: '7px 11px'
            }}>
              {searchMessage}
            </div>
          )}

          {hasSearched && searchResults.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
                Matching Patients ({searchResults.length}) — Click to Select & Load Details
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: '8px', maxHeight: '170px', overflowY: 'auto' }}>
                {searchResults.map((p) => {
                  const isSel = p.id === selectedPatientId;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setSelectedPatientId(p.id)}
                      style={{
                        textAlign: 'left',
                        padding: '9px 11px',
                        borderRadius: '8px',
                        border: isSel ? '2px solid var(--accent-blue)' : '1px solid #cbd5e1',
                        backgroundColor: isSel ? '#eff6ff' : '#ffffff',
                        cursor: 'pointer',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: '8px'
                      }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                          <span style={{ fontSize: '11px', fontWeight: 800, color: 'var(--accent-blue)' }}>{p.id}</span>
                          <span style={{ fontSize: '12.5px', fontWeight: 700, color: 'var(--primary-navy)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {p.full_name}
                          </span>
                        </div>
                        <div style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: '2px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {p.age ?? '?'}y • {p.gender || 'N/A'} • {p.blood_group || 'Blood N/A'}
                        </div>
                      </div>
                      <span style={{
                        fontSize: '10.5px',
                        fontWeight: 700,
                        padding: '3px 8px',
                        borderRadius: '999px',
                        backgroundColor: isSel ? '#0284c7' : '#e2e8f0',
                        color: isSel ? '#ffffff' : '#334155',
                        flexShrink: 0
                      }}>
                        {isSel ? 'Selected' : 'Select'}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Automatic Live Patient Details Card */}
          <div style={{
            backgroundColor: '#ffffff',
            border: '1px solid #e2e8f0',
            borderRadius: '8px',
            padding: '14px'
          }}>
            {detailsLoading ? (
              <div style={{ fontSize: '12.5px', color: 'var(--text-muted)', padding: '6px 0' }}>
                Loading live patient record from database...
              </div>
            ) : selectedBundle?.patient ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '8px', borderBottom: '1px solid #f1f5f9', paddingBottom: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <User size={16} color="var(--primary-navy)" />
                    <span style={{ fontSize: '12px', fontWeight: 800, padding: '2px 8px', borderRadius: '4px', backgroundColor: '#e0f2fe', color: '#0369a1' }}>
                      {selectedBundle.patient.id}
                    </span>
                    <span style={{ fontSize: '14px', fontWeight: 800, color: 'var(--primary-navy)' }}>
                      {selectedBundle.patient.full_name}
                    </span>
                    <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      {selectedBundle.patient.age ?? 'N/A'} yrs • {selectedBundle.patient.gender || 'Unknown'} • Blood: <strong>{selectedBundle.patient.blood_group || 'Unknown'}</strong>
                    </span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    {selectedUnified && (
                      <span style={{ fontSize: '11.5px', fontWeight: 700, padding: '3px 9px', borderRadius: '999px', backgroundColor: '#f0fdf4', color: '#15803d', border: '1px solid #bbf7d0' }}>
                        Completeness: {selectedUnified.completeness_score}%
                      </span>
                    )}
                    <span style={{ fontSize: '11.5px', fontWeight: 700, padding: '3px 9px', borderRadius: '999px', backgroundColor: '#eff6ff', color: '#1d4ed8' }}>
                      Ready for Agent Run
                    </span>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '10px', fontSize: '12px' }}>
                  <div>
                    <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>DOB / Contact: </span>
                    <strong style={{ color: 'var(--text-primary)' }}>
                      {selectedBundle.patient.dob || 'N/A'} • {selectedBundle.patient.contact_phone || 'No Phone'}
                    </strong>
                  </div>
                  <div>
                    <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>Allergies: </span>
                    <strong style={{ color: selectedBundle.patient.allergies && selectedBundle.patient.allergies !== 'None documented' ? '#b91c1c' : 'var(--text-primary)' }}>
                      {selectedBundle.patient.allergies || 'None documented'}
                    </strong>
                  </div>
                  <div>
                    <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>Conditions: </span>
                    <strong style={{ color: 'var(--primary-navy)' }}>
                      {selectedBundle.patient.chronic_conditions || 'None listed'}
                    </strong>
                  </div>
                </div>

                {/* Department Counts & Latest Clinical Snapshots */}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
                  <Activity size={13} color="var(--accent-blue)" />
                  <span style={{ fontSize: '11px', fontWeight: 700, color: 'var(--text-muted)' }}>Main DB Records:</span>
                  {[
                    { label: 'Reg', count: selectedBundle.registration_records?.length || 0 },
                    { label: 'Lab', count: selectedBundle.laboratory_records?.length || 0 },
                    { label: 'Radiology', count: selectedBundle.radiology_records?.length || 0 },
                    { label: 'Pharmacy', count: selectedBundle.pharmacy_records?.length || 0 },
                    { label: 'Nursing', count: selectedBundle.nursing_records?.length || 0 },
                    { label: 'Inpatient', count: selectedBundle.inpatient_records?.length || 0 },
                    { label: 'Appointments', count: selectedBundle.appointment_records?.length || 0 },
                  ].map((d) => (
                    <span
                      key={d.label}
                      style={{
                        fontSize: '11px',
                        fontWeight: 700,
                        padding: '2px 7px',
                        borderRadius: '4px',
                        backgroundColor: d.count > 0 ? '#f1f5f9' : '#fafafa',
                        color: d.count > 0 ? 'var(--primary-navy)' : '#94a3b8',
                        border: '1px solid #e2e8f0'
                      }}
                    >
                      {d.label}: {d.count}
                    </span>
                  ))}
                </div>

                {(selectedBundle.laboratory_records?.length > 0 || selectedBundle.radiology_records?.length > 0 || selectedBundle.pharmacy_records?.length > 0 || selectedBundle.nursing_records?.length > 0) && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '8px', paddingTop: '4px', fontSize: '11.5px', color: 'var(--text-secondary)' }}>
                    {selectedBundle.laboratory_records?.length > 0 && (
                      <div style={{ backgroundColor: '#f8fafc', padding: '7px 10px', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                        <strong style={{ color: 'var(--primary-navy)' }}>Recent Labs: </strong>
                        {selectedBundle.laboratory_records.slice(0, 3).map((l: any) => `${l.test_name}: ${l.result_value}${l.unit ? ' ' + l.unit : ''}${l.is_abnormal ? ' (Abnormal)' : ''}`).join(' | ')}
                      </div>
                    )}
                    {selectedBundle.radiology_records?.length > 0 && (
                      <div style={{ backgroundColor: '#f8fafc', padding: '7px 10px', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                        <strong style={{ color: 'var(--primary-navy)' }}>Radiology: </strong>
                        {selectedBundle.radiology_records.slice(0, 2).map((r: any) => `${r.imaging_type} ${r.body_part}: ${r.impression || r.report_findings || ''}`).join(' | ')}
                      </div>
                    )}
                    {selectedBundle.pharmacy_records?.length > 0 && (
                      <div style={{ backgroundColor: '#f8fafc', padding: '7px 10px', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                        <strong style={{ color: 'var(--primary-navy)' }}>Medications: </strong>
                        {selectedBundle.pharmacy_records.slice(0, 3).map((m: any) => `${m.medicine_name} ${m.strength || ''}`.trim()).join(', ')}
                      </div>
                    )}
                    {selectedBundle.nursing_records?.length > 0 && (
                      <div style={{ backgroundColor: '#f8fafc', padding: '7px 10px', borderRadius: '6px', border: '1px solid #e2e8f0' }}>
                        <strong style={{ color: 'var(--primary-navy)' }}>Latest Vitals: </strong>
                        {(() => {
                          const v = selectedBundle.nursing_records[selectedBundle.nursing_records.length - 1];
                          return [
                            v.vital_bp ? `BP ${v.vital_bp}` : null,
                            v.vital_pulse ? `Pulse ${v.vital_pulse}` : null,
                            v.vital_temp ? `Temp ${v.vital_temp}` : null,
                            v.vital_spo2 ? `SpO2 ${v.vital_spo2}` : null,
                          ].filter(Boolean).join(' • ') || 'Recorded';
                        })()}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <div style={{ fontSize: '12.5px', color: 'var(--text-muted)' }}>
                Search by Patient ID or select a patient to inspect live database details before running the agent.
              </div>
            )}
          </div>
        </div>

        {!isPatient ? (
          <>
        <div style={{
          display: 'grid',
          gridTemplateColumns: selectedTask === 'Generate Patient Education Summary' ? '1.2fr 1.2fr 0.8fr auto' : '1.5fr 1.5fr auto',
          gap: '16px',
          alignItems: 'flex-end',
          paddingBottom: '20px',
          borderBottom: '1px solid var(--border)'
        }}>
          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '6px' }}>
              Selected Patient for Agent Run:
            </label>
            <select
              value={selectedPatientId}
              onChange={(e) => setSelectedPatientId(e.target.value)}
              className="hospiq-input"
              style={{ width: '100%', padding: '10px 12px', fontSize: '14px', fontWeight: 600 }}
            >
              {patients.map(p => (
                <option key={p.id} value={p.id}>
                  {p.id} — {p.full_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '6px' }}>
              Task:
            </label>
            <select
              value={selectedTask}
              onChange={(e) => setSelectedTask(e.target.value)}
              className="hospiq-input"
              style={{ width: '100%', padding: '10px 12px', fontSize: '14px', fontWeight: 600 }}
            >
              {taskOptions.map(t => (
                <option key={t.id} value={t.id}>{t.id}</option>
              ))}
            </select>
          </div>

          {selectedTask === 'Generate Patient Education Summary' && (
            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '6px' }}>
                Language (Challenge B):
              </label>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="hospiq-input"
                style={{ width: '100%', padding: '10px 12px', fontSize: '14px', fontWeight: 600 }}
              >
                <option value="English">English</option>
                <option value="Telugu">Telugu (తెలుగు)</option>
                <option value="Hindi">Hindi (हिन्दी)</option>
                <option value="Tamil">Tamil (தமிழ்)</option>
                <option value="Kannada">Kannada (ಕನ್ನಡ)</option>
              </select>
            </div>
          )}

          <div>
            <button
              onClick={handleRunAgent}
              disabled={isRunning || !canGenerateAgentDocs}
              title={canGenerateAgentDocs ? 'Run Documentation & Validation Agents' : `Role '${currentRole}' has read-only workflow access.`}
              className="hospiq-btn"
              style={{
                padding: '11px 24px',
                fontSize: '14px',
                fontWeight: 800,
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                backgroundColor: canGenerateAgentDocs ? 'var(--primary-teal)' : '#94A3B8',
                cursor: canGenerateAgentDocs ? 'pointer' : 'not-allowed',
                letterSpacing: '0.5px'
              }}
            >
              <Play size={16} fill="currentColor" />
              <span>{isRunning ? 'AGENT RUNNING...' : canGenerateAgentDocs ? 'RUN AGENT' : 'VIEW ONLY ROLE'}</span>
            </button>
          </div>
        </div>

        {/* Live Cross-Source Provenance & Discrepancy Status (100% SQLite-driven) */}
        {selectedBundle?.patient && (
          <div style={{
            marginTop: '16px',
            padding: '10px 14px',
            backgroundColor: '#F0FDF4',
            borderRadius: 'var(--radius-sm)',
            border: '1px solid #BBF7D0',
            fontSize: '12.5px',
            color: '#166534',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '8px'
          }}>
            <div>
              <strong>Live SQLite Provenance ({selectedBundle.patient.id} — {selectedBundle.patient.full_name}):</strong>{' '}
              <span>
                Reg: {selectedBundle.registration_records?.length || 0} | Lab: {selectedBundle.laboratory_records?.length || 0} | Pharmacy: {selectedBundle.pharmacy_records?.length || 0} | Radiology: {selectedBundle.radiology_records?.length || 0} | Nursing: {selectedBundle.nursing_records?.length || 0}
                {selectedUnified?.conflict_fields_json && (() => {
                  try {
                    const c = JSON.parse(selectedUnified.conflict_fields_json);
                    return c.length > 0 ? ` • ${c.length} clinical/cross-source alert(s) tracked` : ' • No unresolved discrepancies';
                  } catch {
                    return '';
                  }
                })()}
              </span>
            </div>
          </div>
        )}
          </>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', paddingTop: '8px' }}>
            <div style={{ padding: '12px 14px', backgroundColor: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: '8px', fontSize: '12.5px', color: '#1E40AF' }}>
              <strong>Patient Read-Only Portal:</strong> You have read-only access to your Unified Health Record and Physician-Approved Care / Medication Summaries.
            </div>
            {approvedPatientDocs.length === 0 ? (
              <div style={{ padding: '14px', border: '1px solid var(--border)', borderRadius: '8px', fontSize: '12.5px', color: 'var(--secondary-text)' }}>
                No approved summaries available yet. Check &quot;My Documents&quot; or &quot;My Health Record&quot; in the sidebar.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                <div style={{ fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                  Your Approved Clinical &amp; Education Summaries ({approvedPatientDocs.length})
                </div>
                {approvedPatientDocs.map((doc) => (
                  <div key={doc.id} style={{ padding: '12px', border: '1px solid var(--border)', borderRadius: '8px', backgroundColor: '#FFFFFF' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
                      <strong style={{ fontSize: '13px', color: 'var(--primary-navy)' }}>{doc.title}</strong>
                      <span className="badge badge-success">{doc.validation_status}</span>
                    </div>
                    <ClinicalReportViewer content={doc.content} />
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Multi-Layered Architecture Workflow Pipeline */}
        <div style={{ marginTop: '24px' }}>
          <div style={{
            fontSize: '13px',
            fontWeight: 800,
            textTransform: 'uppercase',
            letterSpacing: '0.8px',
            color: 'var(--primary-navy)',
            marginBottom: '12px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <ShieldCheck size={16} color="var(--primary-teal)" />
              <span>Multi-Layered System Pipeline</span>
            </div>
            <span style={{ fontSize: '11px', color: 'var(--secondary-text)', fontWeight: 600, textTransform: 'none' }}>
              Layer 1 through 5 Active
            </span>
          </div>

          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(5, 1fr)',
            gap: '10px'
          }}>
            {/* Layer 1 */}
            <div style={{
              backgroundColor: '#F8FAFC',
              border: '1px solid #BAE6FD',
              borderRadius: '8px',
              padding: '12px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px'
            }}>
              <div style={{ fontSize: '10.5px', fontWeight: 700, color: '#0284C7', textTransform: 'uppercase' }}>
                Layer 1: Security
              </div>
              <div style={{ fontSize: '12.5px', fontWeight: 700, color: '#0F172A' }}>
                2FA &amp; Entry Gateway
              </div>
              <div style={{ fontSize: '11px', color: '#059669', display: 'flex', alignItems: 'center', gap: '4px', fontWeight: 600 }}>
                <CheckCircle2 size={13} />
                <span>Verified &amp; Logged</span>
              </div>
            </div>

            {/* Layer 2 */}
            <div style={{
              backgroundColor: '#F8FAFC',
              border: '1px solid #BAE6FD',
              borderRadius: '8px',
              padding: '12px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px'
            }}>
              <div style={{ fontSize: '10.5px', fontWeight: 700, color: '#0284C7', textTransform: 'uppercase' }}>
                Layer 2: Role Interface
              </div>
              <div style={{ fontSize: '12.5px', fontWeight: 700, color: '#0F172A' }}>
                {currentRole} Portal
              </div>
              <div style={{ fontSize: '11px', color: '#059669', display: 'flex', alignItems: 'center', gap: '4px', fontWeight: 600 }}>
                <CheckCircle2 size={13} />
                <span>RBAC Scoped</span>
              </div>
            </div>

            {/* Layer 3 */}
            <div style={{
              backgroundColor: isRunning ? '#F0F9FF' : generatedDoc ? '#ECFDF5' : '#F8FAFC',
              border: `1px solid ${isRunning ? '#0284C7' : generatedDoc ? '#A7F3D0' : '#E2E8F0'}`,
              borderRadius: '8px',
              padding: '12px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px',
              transition: 'all 0.3s'
            }}>
              <div style={{ fontSize: '10.5px', fontWeight: 700, color: '#0284C7', textTransform: 'uppercase' }}>
                Layer 3: Clinical Core
              </div>
              <div style={{ fontSize: '12.5px', fontWeight: 700, color: '#0F172A' }}>
                Multi-Agent Synthesis
              </div>
              <div style={{
                fontSize: '11px',
                color: isRunning ? '#0284C7' : generatedDoc ? '#059669' : '#64748B',
                display: 'flex',
                alignItems: 'center',
                gap: '4px',
                fontWeight: 600
              }}>
                <CheckCircle2 size={13} />
                <span>{isRunning ? 'Synthesizing...' : generatedDoc ? 'Draft Grounded' : 'Ready to Run'}</span>
              </div>
            </div>

            {/* Layer 4 */}
            <div style={{
              backgroundColor: '#F8FAFC',
              border: '1px solid #E2E8F0',
              borderRadius: '8px',
              padding: '12px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px'
            }}>
              <div style={{ fontSize: '10.5px', fontWeight: 700, color: '#64748B', textTransform: 'uppercase' }}>
                Layer 4: Ingestion
              </div>
              <div style={{ fontSize: '12.5px', fontWeight: 700, color: '#0F172A' }}>
                DB &amp; PDF Sync
              </div>
              <div style={{ fontSize: '11px', color: '#059669', display: 'flex', alignItems: 'center', gap: '4px', fontWeight: 600 }}>
                <CheckCircle2 size={13} />
                <span>Normalized (8 Depts)</span>
              </div>
            </div>

            {/* Layer 5 */}
            <div style={{
              backgroundColor: reviewStatus === 'APPROVED' ? '#ECFDF5' : '#F8FAFC',
              border: `1px solid ${reviewStatus === 'APPROVED' ? '#A7F3D0' : '#E2E8F0'}`,
              borderRadius: '8px',
              padding: '12px',
              display: 'flex',
              flexDirection: 'column',
              gap: '4px'
            }}>
              <div style={{ fontSize: '10.5px', fontWeight: 700, color: '#64748B', textTransform: 'uppercase' }}>
                Layer 5: Governance
              </div>
              <div style={{ fontSize: '12.5px', fontWeight: 700, color: '#0F172A' }}>
                Provenance &amp; Sign-Off
              </div>
              <div style={{
                fontSize: '11px',
                color: reviewStatus === 'APPROVED' ? '#059669' : '#D97706',
                display: 'flex',
                alignItems: 'center',
                gap: '4px',
                fontWeight: 600
              }}>
                <ShieldCheck size={13} />
                <span>{reviewStatus === 'APPROVED' ? 'Attested & Logged' : 'Pending Sign-Off'}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Generated Document Area (Mirrors Page 20-21) */}
        {generatedDoc && (
          <div style={{ marginTop: '24px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              borderBottom: '2px solid var(--primary-navy)',
              paddingBottom: '8px'
            }}>
              <div style={{ fontSize: '15px', fontWeight: 800, color: 'var(--primary-navy)', textTransform: 'uppercase' }}>
                Generated Document: {generatedDoc.title}
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                {canModifyGenerated && (
                  <button
                    onClick={() => setIsEditing(!isEditing)}
                    className="hospiq-btn-outline"
                    style={{ padding: '6px 12px', fontSize: '12px', display: 'flex', alignItems: 'center', gap: '6px' }}
                  >
                    <Edit3 size={14} />
                    <span>{isEditing ? 'Cancel Editing' : isParamedic ? 'Edit Handover Draft' : 'Modify / Edit Draft'}</span>
                  </button>
                )}
              </div>
            </div>

            {isEditing ? (
              <div>
                <textarea
                  value={editedContent}
                  onChange={(e) => setEditedContent(e.target.value)}
                  className="hospiq-input"
                  style={{ width: '100%', height: '320px', fontFamily: 'monospace', fontSize: '13px', lineHeight: '1.5' }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', marginTop: '10px' }}>
                  <button onClick={() => setIsEditing(false)} className="hospiq-btn-outline">Cancel</button>
                  <button onClick={handleSaveEdit} className="hospiq-btn">Save Changes</button>
                </div>
              </div>
            ) : (
              <ClinicalReportViewer content={generatedDoc.content} />
            )}

            {/* Validation Result Box (Exact Format from Page 6 & 21) */}
            <div style={{
              border: '2px solid #E2E8F0',
              borderRadius: 'var(--radius-sm)',
              padding: '16px 20px',
              backgroundColor: reviewStatus === 'APPROVED' ? '#F0FDF4' : '#FFFBEB',
              borderLeft: `6px solid ${reviewStatus === 'APPROVED' ? 'var(--success)' : 'var(--warning)'}`
            }}>
              <div style={{ fontSize: '13px', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.8px', color: 'var(--primary-navy)' }}>
                VALIDATION RESULT
              </div>
              <div style={{ fontSize: '14px', fontWeight: 700, marginTop: '4px', color: reviewStatus === 'APPROVED' ? 'var(--success)' : 'var(--warning)' }}>
                Status: {reviewStatus}
              </div>

              {validationScorecard && (
                <div style={{ marginTop: '10px', fontSize: '13px', color: 'var(--primary-text)' }}>
                  <div><strong>Checks Passed:</strong> {validationScorecard.passed_checks} of {validationScorecard.total_checks} | <strong>Warnings:</strong> {validationScorecard.warnings_count} | <strong>Violations:</strong> {validationScorecard.failed_checks}</div>
                  <div style={{ marginTop: '4px', color: 'var(--secondary-text)' }}>
                    <strong>Action:</strong> {reviewStatus === 'APPROVED' ? 'Approved by Attending Physician.' : 'Human review required before record commitment.'}
                  </div>
                </div>
              )}

              {/* Human Review Decision Buttons */}
              <div style={{
                display: 'flex',
                gap: '12px',
                marginTop: '16px',
                paddingTop: '12px',
                borderTop: '1px solid rgba(0,0,0,0.08)',
                flexWrap: 'wrap',
                alignItems: 'center',
              }}>
                {isDoctor && (
                  <button
                    onClick={handleApprove}
                    disabled={isGeneratedApproved}
                    style={{
                      backgroundColor: 'var(--success)',
                      color: '#FFFFFF',
                      border: 'none',
                      padding: '8px 20px',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: 700,
                      fontSize: '13px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                      cursor: 'pointer',
                      opacity: !isGeneratedApproved ? 1 : 0.6
                    }}
                  >
                    <Check size={16} />
                    <span>[ Approve ]</span>
                  </button>
                )}

                {isDoctor && isGeneratedEmergency && !isGeneratedCosigned && (
                  <button
                    onClick={handleDoctorCosign}
                    style={{
                      backgroundColor: '#059669',
                      color: '#FFFFFF',
                      border: 'none',
                      padding: '8px 18px',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: 700,
                      fontSize: '13px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                      cursor: 'pointer',
                    }}
                  >
                    <CheckCircle2 size={16} />
                    <span>Co-Sign Emergency Override</span>
                  </button>
                )}

                {canModifyGenerated && (
                  <button
                    onClick={() => setIsEditing(true)}
                    disabled={isEditing}
                    style={{
                      backgroundColor: '#FFFFFF',
                      color: 'var(--primary-navy)',
                      border: '1px solid var(--border)',
                      padding: '8px 20px',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: 700,
                      fontSize: '13px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                      cursor: 'pointer',
                    }}
                  >
                    <Edit3 size={16} />
                    <span>{isParamedic ? '[ Edit Handover for Doctor Review ]' : '[ Modify ]'}</span>
                  </button>
                )}

                {canParamedicBreakGlassHub && (
                  <button
                    onClick={() => setShowBreakGlassModal(true)}
                    disabled={breakGlassSubmitting}
                    style={{
                      backgroundColor: '#FFFFFF',
                      color: '#9A3412',
                      border: '1px solid #FDBA74',
                      padding: '8px 16px',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: 700,
                      fontSize: '12.5px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                      cursor: 'pointer'
                    }}
                  >
                    <Lock size={14} color="#EA580C" />
                    <span>Unlock Break-Glass Emergency Protocol</span>
                  </button>
                )}

                {isParamedic && isGeneratedApproved && (
                  <span style={{ fontSize: '12px', fontWeight: 700, color: '#9A3412' }}>
                    {isGeneratedEmergency
                      ? '🚨 Break-Glass Logged in Audit Trail • Alerted Attending Physician for Co-Sign'
                      : '✓ Document Approved & Locked'}
                  </span>
                )}

                {isDoctor && (
                  <button
                    onClick={handleReject}
                    disabled={reviewStatus === 'REJECTED'}
                    style={{
                      backgroundColor: 'var(--error)',
                      color: '#FFFFFF',
                      border: 'none',
                      padding: '8px 20px',
                      borderRadius: 'var(--radius-sm)',
                      fontWeight: 700,
                      fontSize: '13px',
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                      cursor: 'pointer',
                      opacity: 1
                    }}
                  >
                    <X size={16} />
                    <span>[ Reject ]</span>
                  </button>
                )}

                {!isDoctor && !isParamedic && (
                  <span style={{ fontSize: '12px', color: 'var(--secondary-text)', alignSelf: 'center' }}>
                    (Log in as <strong>Doctor</strong> to Approve/Reject, or <strong>Paramedic</strong> to stage Acute Handovers / guarded Break-Glass)
                  </span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {generatedDoc && (
        <EmergencyBreakGlassModal
          isOpen={showBreakGlassModal}
          onClose={() => setShowBreakGlassModal(false)}
          patientId={generatedDoc.patient_id}
          docTitle={generatedDoc.title}
          docType={generatedDoc.doc_type}
          submitting={breakGlassSubmitting}
          onConfirm={handleEmergencyConfirm}
        />
      )}

      {/* FHIR Modal (Challenge A) */}
      {showFhirModal && fhirData && (
        <div style={{
          position: 'fixed',
          top: 0, left: 0, right: 0, bottom: 0,
          backgroundColor: 'rgba(16, 38, 63, 0.6)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          zIndex: 1000, padding: '20px'
        }}>
          <div className="hospiq-card" style={{ width: '750px', maxHeight: '85vh', display: 'flex', flexDirection: 'column' }}>
            <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <h3 style={{ fontSize: '16px', fontWeight: 800, color: 'var(--primary-navy)' }}>
                  Challenge A — FHIR Resource Representation
                </h3>
                <div style={{ fontSize: '12px', color: 'var(--secondary-text)' }}>
                  Standardized FHIR Bundle (Patient, Encounter, Observation, DiagnosticReport, MedicationRequest)
                </div>
              </div>
              <button onClick={() => setShowFhirModal(false)} style={{ background: 'none', border: 'none', fontSize: '18px', cursor: 'pointer' }}>✕</button>
            </div>
            <pre style={{
              flex: 1,
              padding: '16px',
              backgroundColor: '#0F172A',
              color: '#38BDF8',
              fontFamily: 'monospace',
              fontSize: '12px',
              overflow: 'auto',
              maxHeight: '60vh'
            }}>
              {JSON.stringify(fhirData, null, 2)}
            </pre>
            <div style={{ padding: '12px 20px', borderTop: '1px solid var(--border)', display: 'flex', justifyContent: 'flex-end' }}>
              <button onClick={() => setShowFhirModal(false)} className="hospiq-btn">Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

