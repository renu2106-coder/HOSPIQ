import React, { useEffect, useState } from 'react';
import { ClinicalDocument, ValidationResult, ValidationCheck, DocumentVersion } from '../types';
import { api } from '../services/api';
import { ClinicalReportViewer } from '../components/ClinicalReportViewer';
import {
  EmergencyBreakGlassModal,
  EMS_ALLOWED_DOC_TYPES,
  BreakGlassSubmitPayload,
} from '../components/EmergencyBreakGlassModal';
import { stripReportMarkdown } from '../utils/formatClinicalReport';
import {
  FileText, Sparkles, CheckCircle2, AlertTriangle, XCircle,
  Clock, Edit3, Check, X, History, ArrowRight, ShieldCheck, Stethoscope, Lock
} from 'lucide-react';

interface DocumentationPageProps {
  currentRole: string;
  dbRevision?: number;
  onDatabaseSynced?: () => void;
}

export const DocumentationPage: React.FC<DocumentationPageProps> = ({
  currentRole,
  dbRevision = 0,
  onDatabaseSynced,
}) => {
  const [documents, setDocuments] = useState<ClinicalDocument[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<ClinicalDocument | null>(null);
  const [patientIdInput, setPatientIdInput] = useState('P001');
  const [docType, setDocType] = useState('Clinical Summary');
  const [prompt, setPrompt] = useState('Generate a comprehensive clinical summary of this patient\'s available medical records.');
  const [generating, setGenerating] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [editedContent, setEditedContent] = useState('');
  const [doctorNotes, setDoctorNotes] = useState('');
  const [reviewing, setReviewing] = useState(false);
  const [showBreakGlassModal, setShowBreakGlassModal] = useState(false);
  const [validationScorecard, setValidationScorecard] = useState<ValidationResult | null>(null);
  const [versions, setVersions] = useState<DocumentVersion[]>([]);
  const [showVersions, setShowVersions] = useState(false);
  const [loading, setLoading] = useState(true);

  const isDoctor = currentRole === 'Doctor';
  const isParamedic = currentRole === 'Paramedic';
  const canEdit = isDoctor || isParamedic;
  const isApprovedDoc = selectedDoc?.validation_status === 'Approved';
  const isEmergencyIssuedDoc = Boolean(selectedDoc?.doctor_notes?.includes('[EMERGENCY DIRECT ISSUE'));
  const isEmergencyCosigned = Boolean(
    selectedDoc?.doctor_notes?.includes('[PHYSICIAN CO-SIGNED') ||
      selectedDoc?.doctor_notes?.includes('DOCTOR CO-SIGNED')
  );
  const isEmsAllowedDoc = Boolean(selectedDoc && EMS_ALLOWED_DOC_TYPES.includes(selectedDoc.doc_type));
  const canEditSelectedDoc = Boolean(
    selectedDoc && !isApprovedDoc && (isDoctor || (isParamedic && isEmsAllowedDoc))
  );
  const canParamedicBreakGlass = Boolean(selectedDoc && isParamedic && !isApprovedDoc && isEmsAllowedDoc);

  useEffect(() => {
    loadDocuments();
  }, [dbRevision]);

  const loadDocuments = async () => {
    setLoading(true);
    try {
      const docs = await api.documents.list();
      setDocuments(docs);
      if (docs.length > 0 && !selectedDoc) {
        selectDocument(docs[0].id);
      }
    } catch (err) {
      console.error('Failed to load documents:', err);
    } finally {
      setLoading(false);
    }
  };

  const selectDocument = async (docId: number) => {
    try {
      const doc = await api.documents.get(docId);
      setSelectedDoc(doc);
      setEditedContent(stripReportMarkdown(doc.content));
      setIsEditing(false);
      setDoctorNotes(doc.doctor_notes || '');

      // Load validation result
      const valResults = await api.validation.getValidationResults(docId);
      if (valResults && valResults.length > 0) {
        setValidationScorecard(valResults[0]);
      } else {
        setValidationScorecard(null);
      }

      // Load versions
      const vers = await api.documents.getVersions(docId);
      setVersions(vers);
    } catch (err) {
      console.error('Error fetching document details:', err);
    }
  };

  const handleGenerate = async () => {
    if (!patientIdInput) return;
    setGenerating(true);
    try {
      const doc = await api.documents.generate({
        patient_id: patientIdInput.trim().toUpperCase(),
        doc_type: docType,
        natural_language_request: prompt,
      });
      await loadDocuments();
      await selectDocument(doc.id);
      onDatabaseSynced?.();
    } catch (err: any) {
      alert('Generation error: ' + err.message);
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!selectedDoc || !canEditSelectedDoc) return;
    try {
      const updated = await api.documents.edit(selectedDoc.id, {
        content: editedContent,
        change_summary: isParamedic ? 'Paramedic field handover draft staged for Doctor Review.' : 'Physician revision and clinical adjustments.'
      });
      setSelectedDoc(updated);
      setIsEditing(false);
      await selectDocument(updated.id);
      await loadDocuments();
      onDatabaseSynced?.();
    } catch (err: any) {
      alert('Failed to save document revision: ' + err.message);
    }
  };

  const handleReviewAction = async (action: 'APPROVE' | 'REJECT' | 'COSIGN_EMERGENCY') => {
    if (!selectedDoc || !isDoctor) return;
    setReviewing(true);
    try {
      const reviewed = await api.documents.review(selectedDoc.id, {
        action,
        doctor_notes: doctorNotes || (action === 'COSIGN_EMERGENCY' ? 'Attending Physician verified and co-signed EMS Break-Glass record.' : ''),
      });
      setSelectedDoc(reviewed);
      await selectDocument(reviewed.id);
      await loadDocuments();
      onDatabaseSynced?.();
    } catch (err: any) {
      alert('Review action failed: ' + err.message);
    } finally {
      setReviewing(false);
    }
  };

  const handleEmergencyConfirm = async (payload: BreakGlassSubmitPayload) => {
    if (!selectedDoc || !isParamedic) return;
    setReviewing(true);
    try {
      const reviewed = await api.documents.review(selectedDoc.id, {
        action: 'APPROVE',
        is_emergency: true,
        emergency_category: payload.emergency_category,
        emergency_override_reason: payload.emergency_override_reason,
        patient_id_confirm: payload.patient_id_confirm,
        emergency_pin: payload.emergency_pin,
        field_vitals: payload.field_vitals,
        doctor_notes: doctorNotes || undefined,
      });
      setShowBreakGlassModal(false);
      setSelectedDoc(reviewed);
      await selectDocument(reviewed.id);
      await loadDocuments();
      onDatabaseSynced?.();
    } finally {
      setReviewing(false);
    }
  };

  const quickPrompts = [
    'Generate a summary of this patient\'s available medical records.',
    'Prepare a visit summary using the latest available records.',
    'Generate a discharge summary using the available inpatient information.',
    'Summarize the patient\'s recent laboratory results and abnormal findings.'
  ];

  return (
    <div style={{ padding: '28px', maxWidth: '1350px', margin: '0 auto' }}>
      {/* Title */}
      <div style={{ marginBottom: '20px' }}>
        <h2 style={{ fontSize: '20px', fontWeight: 700, color: 'var(--primary-navy)' }}>
          AI Clinical Documentation & Verification Studio
        </h2>
        <p style={{ fontSize: '13px', color: 'var(--secondary-text)', marginTop: '2px' }}>
          Grounded multi-agent synthesis with 7-point validation and mandatory physician attestation.
        </p>
      </div>

      {/* Generation Workspace Card */}
      {canEdit && (
        <div className="card" style={{ marginBottom: '24px', backgroundColor: '#FBFDFF' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
            <Sparkles size={18} color="var(--primary-teal)" />
            <h3 style={{ fontSize: '15px', fontWeight: 700, color: 'var(--primary-navy)' }}>
              {isParamedic ? 'Paramedic Emergency Documentation Draft' : 'Orchestrate New Clinical Document Draft'}
            </h3>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.5fr 2fr auto', gap: '12px', alignItems: 'flex-end' }}>
            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: 'var(--primary-text)', marginBottom: '4px' }}>
                Patient ID
              </label>
              <input
                type="text"
                value={patientIdInput}
                onChange={(e) => setPatientIdInput(e.target.value)}
                placeholder="e.g. P001"
                style={{
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '13px'
                }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: 'var(--primary-text)', marginBottom: '4px' }}>
                Document Type
              </label>
              <select
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
                style={{
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '13px'
                }}
              >
                <option value="Clinical Summary">Clinical Summary</option>
                <option value="Patient Visit Summary">Patient Visit Summary</option>
                <option value="Patient Timeline">Patient Timeline</option>
                {!isParamedic && <option value="Laboratory Summary">Laboratory Summary</option>}
                {!isParamedic && <option value="Discharge Summary">Discharge Summary</option>}
                {!isParamedic && <option value="Patient Education Summary">Patient Education Summary</option>}
                {!isParamedic && <option value="Medication Explanation">Medication Explanation</option>}
              </select>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '12px', fontWeight: 600, color: 'var(--primary-text)', marginBottom: '4px' }}>
                Natural Language Request
              </label>
              <input
                type="text"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Specific instructions for the Documentation Agent..."
                style={{
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '13px'
                }}
              />
            </div>

            <button
              onClick={handleGenerate}
              disabled={generating}
              className="btn-primary"
              style={{ padding: '9px 18px', whiteSpace: 'nowrap' }}
            >
              <Sparkles size={16} />
              <span>{generating ? 'Agents Synthesizing...' : 'Synthesize Draft'}</span>
            </button>
          </div>

          {/* Quick suggestions */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '12px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '11px', fontWeight: 600, color: 'var(--secondary-text)' }}>Prompt Presets:</span>
            {quickPrompts.map((preset, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => setPrompt(preset)}
                style={{
                  padding: '3px 8px',
                  fontSize: '11.5px',
                  borderRadius: '12px',
                  border: '1px solid var(--border)',
                  backgroundColor: '#FFFFFF',
                  color: 'var(--primary-text)',
                  cursor: 'pointer'
                }}
              >
                {preset}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Main Grid: Document List Sidebar + Document Review View */}
      <div style={{ display: 'grid', gridTemplateColumns: '320px 1fr', gap: '20px' }}>
        {/* Left: Document List */}
        <div className="card" style={{ padding: '16px', maxHeight: '720px', overflowY: 'auto' }}>
          <h3 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '12px' }}>
            Generated Documents ({documents.length})
          </h3>

          {loading ? (
            <div style={{ fontSize: '12.5px', color: 'var(--secondary-text)', textAlign: 'center', padding: '20px' }}>
              Loading documents...
            </div>
          ) : documents.length === 0 ? (
            <div style={{ fontSize: '12.5px', color: 'var(--secondary-text)', textAlign: 'center', padding: '20px' }}>
              No clinical documents on file.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  onClick={() => selectDocument(doc.id)}
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-sm)',
                    border: `1px solid ${selectedDoc?.id === doc.id ? 'var(--primary-teal)' : 'var(--border)'}`,
                    backgroundColor: selectedDoc?.id === doc.id ? '#F0F9F8' : '#FFFFFF',
                    cursor: 'pointer',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '4px'
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                      {doc.patient_id} • {doc.doc_type}
                    </span>
                    <span className={`badge ${
                      doc.validation_status === 'Approved' ? 'badge-success' :
                      doc.validation_status === 'Validation Failed' ? 'badge-error' :
                      'badge-warning'
                    }`} style={{ fontSize: '10.5px' }}>
                      {doc.validation_status}
                    </span>
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>
                    Created: {new Date(doc.created_at).toLocaleDateString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Document Inspector & Review Workspace */}
        {selectedDoc ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Top Status & Attestation Controls Card */}
            <div className="card">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <h3 style={{ fontSize: '16px', fontWeight: 800, color: 'var(--primary-navy)' }}>
                      {selectedDoc.title}
                    </h3>
                    <span className={`badge ${
                      selectedDoc.validation_status === 'Approved' ? 'badge-success' :
                      selectedDoc.validation_status === 'Validation Failed' ? 'badge-error' :
                      'badge-warning'
                    }`}>
                      {selectedDoc.validation_status}
                    </span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--secondary-text)', marginTop: '2px' }}>
                    Patient: <strong>{selectedDoc.patient_id}</strong> • Created: {new Date(selectedDoc.created_at).toLocaleString()}
                  </div>
                </div>

                <div style={{ display: 'flex', gap: '8px' }}>
                  <button
                    onClick={() => setShowVersions(!showVersions)}
                    className="btn-secondary"
                    style={{ fontSize: '12px', padding: '6px 12px' }}
                  >
                    <History size={14} />
                    <span>Version History ({versions.length})</span>
                  </button>

                  {canEditSelectedDoc && !isEditing && (
                    <button
                      onClick={() => setIsEditing(true)}
                      className="btn-secondary"
                      style={{ fontSize: '12px', padding: '6px 12px' }}
                    >
                      <Edit3 size={14} />
                      <span>{isParamedic ? 'Edit Handover Draft (Paramedic)' : 'Edit Content'}</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Review & Attestation Banner */}
              {isDoctor ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  {isApprovedDoc && isEmergencyIssuedDoc && (
                    <div
                      style={{
                        padding: '12px 16px',
                        borderRadius: 'var(--radius-sm)',
                        backgroundColor: isEmergencyCosigned ? '#F0FDF4' : '#FEF2F2',
                        border: `1px solid ${isEmergencyCosigned ? '#86EFAC' : '#FCA5A5'}`,
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        gap: '12px',
                      }}
                    >
                      <div style={{ fontSize: '12.5px', color: isEmergencyCosigned ? '#166534' : '#991B1B' }}>
                        <strong>
                          {isEmergencyCosigned
                            ? '✓ Emergency Override Verified & Physician Co-Signed'
                            : '🚨 Paramedic Break-Glass Issuance — Post-Hoc Physician Co-Sign Required'}
                        </strong>
                        <div style={{ fontSize: '11.5px', marginTop: '3px', wordBreak: 'break-word' }}>
                          {selectedDoc.doctor_notes}
                        </div>
                      </div>
                      {!isEmergencyCosigned && (
                        <button
                          onClick={() => handleReviewAction('COSIGN_EMERGENCY')}
                          disabled={reviewing}
                          className="btn-primary"
                          style={{
                            padding: '8px 14px',
                            fontSize: '12.5px',
                            backgroundColor: '#059669',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          <CheckCircle2 size={15} />
                          <span>Co-Sign &amp; Verify Override</span>
                        </button>
                      )}
                    </div>
                  )}

                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: '#F8FAFC',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '16px'
                  }}>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '4px' }}>
                        Physician Attestation &amp; Clinical Review Notes:
                      </div>
                      <input
                        type="text"
                        value={doctorNotes}
                        onChange={(e) => setDoctorNotes(e.target.value)}
                        placeholder="Enter physician sign-off notes or revision rationale..."
                        style={{
                          width: '100%',
                          padding: '6px 10px',
                          borderRadius: 'var(--radius-sm)',
                          border: '1px solid var(--border)',
                          fontSize: '12.5px'
                        }}
                      />
                    </div>

                    <div style={{ display: 'flex', gap: '8px', flexShrink: 0 }}>
                      <button
                        onClick={() => handleReviewAction('APPROVE')}
                        disabled={reviewing}
                        className="btn-primary"
                        style={{ padding: '8px 14px', fontSize: '13px', backgroundColor: 'var(--success)' }}
                      >
                        <Check size={16} />
                        <span>Approve Document</span>
                      </button>
                      <button
                        onClick={() => handleReviewAction('REJECT')}
                        disabled={reviewing}
                        className="btn-secondary"
                        style={{ padding: '8px 14px', fontSize: '13px', color: 'var(--error)' }}
                      >
                        <X size={16} />
                        <span>Reject</span>
                      </button>
                    </div>
                  </div>
                </div>
              ) : isParamedic ? (
                isApprovedDoc ? (
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: isEmergencyIssuedDoc ? '#FFF7ED' : '#F0FDF4',
                    borderRadius: 'var(--radius-sm)',
                    border: `1px solid ${isEmergencyIssuedDoc ? '#FDBA74' : '#BBF7D0'}`,
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '12px',
                  }}>
                    <div style={{ fontSize: '12px', color: isEmergencyIssuedDoc ? '#9A3412' : '#166534' }}>
                      <div style={{ fontWeight: 800 }}>
                        {isEmergencyIssuedDoc
                          ? isEmergencyCosigned
                            ? '✓ Emergency Break-Glass Issued & Verified by Physician'
                            : '🚨 Emergency Break-Glass Issued — Logged & Awaiting Physician Co-Sign'
                          : '✓ Approved & Clinically Locked Document'}
                      </div>
                      <div style={{ marginTop: '3px', fontSize: '11.5px' }}>
                        {isEmergencyIssuedDoc
                          ? selectedDoc.doctor_notes
                          : 'This document is already approved. Routine edits and emergency bypass controls are locked.'}
                      </div>
                    </div>
                    <span className="badge badge-success" style={{ flexShrink: 0 }}>
                      <Lock size={12} style={{ marginRight: '4px' }} /> Locked
                    </span>
                  </div>
                ) : !isEmsAllowedDoc ? (
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: '#F8FAFC',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid var(--border)',
                    fontSize: '12px',
                    color: 'var(--secondary-text)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                  }}>
                    <ShieldCheck size={16} color="var(--primary-navy)" />
                    <span>
                      <strong>Routine Governance Scope:</strong> <strong>{selectedDoc.doc_type}</strong> requires Attending Doctor approval and cannot be edited or Break-Glass issued by Paramedic role.
                    </span>
                  </div>
                ) : (
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: '#F8FAFC',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid #CBD5E1',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '16px',
                    flexWrap: 'wrap',
                  }}>
                    <div style={{ flex: 1, minWidth: '240px' }}>
                      <div style={{ fontSize: '12px', fontWeight: 800, color: 'var(--primary-navy)', marginBottom: '2px' }}>
                        Standard EMS Handover Rule (Doctor Review First)
                      </div>
                      <div style={{ fontSize: '11.5px', color: 'var(--secondary-text)', lineHeight: 1.4 }}>
                        Click <strong>Edit Handover Draft</strong> above for normal updates — your draft safely stays in <strong>Pending Doctor Review</strong>. Only unlock Break-Glass if waiting for a Doctor risks patient life (PIN + 15-char reason + Audit &amp; Alert logged).
                      </div>
                    </div>

                    {canParamedicBreakGlass && (
                      <button
                        type="button"
                        onClick={() => setShowBreakGlassModal(true)}
                        disabled={reviewing}
                        style={{
                          padding: '8px 14px',
                          fontSize: '12px',
                          fontWeight: 700,
                          backgroundColor: '#FFFFFF',
                          color: '#9A3412',
                          border: '1px solid #FDBA74',
                          borderRadius: 'var(--radius-sm)',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          cursor: 'pointer',
                          flexShrink: 0,
                        }}
                      >
                        <Lock size={14} color="#EA580C" />
                        <span>Unlock Break-Glass Protocol</span>
                      </button>
                    )}
                  </div>
                )
              ) : (
                <div style={{
                  padding: '10px 14px',
                  backgroundColor: '#F8FAFC',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  fontSize: '12px',
                  color: 'var(--secondary-text)'
                }}>
                  <strong>Notice:</strong> Document review is reserved for Doctors and Paramedics (in emergency overrides). Your role ({currentRole}) has read-only access.
                </div>
              )}
            </div>

            {/* Validation Scorecard Card */}
            {validationScorecard && (
              <div className="card" style={{ backgroundColor: '#FCFDFE' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <ShieldCheck size={18} color="var(--clinical-blue)" />
                    <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                      7-Point Validation Agent Scorecard
                    </h4>
                  </div>
                  <div style={{ fontSize: '12px', fontWeight: 600 }}>
                    Score: <span style={{ color: 'var(--success)' }}>{validationScorecard.passed_checks} Passed</span> •{' '}
                    <span style={{ color: 'var(--warning)' }}>{validationScorecard.warnings_count} Warnings</span> •{' '}
                    <span style={{ color: 'var(--error)' }}>{validationScorecard.failed_checks} Failed</span>
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '8px' }}>
                  {JSON.parse(validationScorecard.details_json).map((check: ValidationCheck) => (
                    <div
                      key={check.check_id}
                      style={{
                        padding: '8px 10px',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--border)',
                        backgroundColor: '#FFFFFF',
                        display: 'flex',
                        alignItems: 'flex-start',
                        gap: '8px'
                      }}
                    >
                      {check.status === 'Passed' && <CheckCircle2 size={16} color="var(--success)" style={{ flexShrink: 0, marginTop: '2px' }} />}
                      {check.status === 'Warning' && <AlertTriangle size={16} color="var(--warning)" style={{ flexShrink: 0, marginTop: '2px' }} />}
                      {check.status === 'Failed' && <XCircle size={16} color="var(--error)" style={{ flexShrink: 0, marginTop: '2px' }} />}
                      <div>
                        <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-text)' }}>
                          {check.name}
                        </div>
                        <div style={{ fontSize: '11px', color: 'var(--secondary-text)', lineHeight: 1.3 }}>
                          {check.explanation}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Document Content Workspace */}
            <div className="card">
              {isEditing ? (
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                    <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                      Editing Clinical Text
                    </span>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button onClick={handleSaveEdit} className="btn-primary" style={{ padding: '6px 12px', fontSize: '12px' }}>
                        Save Revision
                      </button>
                      <button onClick={() => setIsEditing(false)} className="btn-secondary" style={{ padding: '6px 12px', fontSize: '12px' }}>
                        Cancel
                      </button>
                    </div>
                  </div>
                  <textarea
                    rows={18}
                    value={editedContent}
                    onChange={(e) => setEditedContent(e.target.value)}
                    style={{
                      width: '100%',
                      padding: '12px',
                      borderRadius: 'var(--radius-sm)',
                      border: '1px solid var(--border)',
                      fontFamily: 'monospace',
                      fontSize: '13px',
                      lineHeight: 1.5,
                      outline: 'none'
                    }}
                  />
                </div>
              ) : (
                <ClinicalReportViewer content={selectedDoc.content} compact />
              )}
            </div>

            {/* Version History Drawer */}
            {showVersions && (
              <div className="card">
                <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '10px' }}>
                  Immutable Document Versions
                </h4>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {versions.map((v) => (
                    <div
                      key={v.id}
                      style={{
                        padding: '10px 12px',
                        backgroundColor: '#F8FAFC',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--border)',
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center'
                      }}
                    >
                      <div>
                        <span style={{ fontSize: '12.5px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                          Version {v.version_number}
                        </span>
                        <span style={{ fontSize: '12px', color: 'var(--secondary-text)', marginLeft: '8px' }}>
                          {v.change_summary || 'No description'}
                        </span>
                      </div>
                      <span style={{ fontSize: '11px', color: 'var(--secondary-text)' }}>
                        {new Date(v.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="card" style={{ padding: '40px', textAlign: 'center', color: 'var(--secondary-text)' }}>
            Select a document from the left or generate a new draft using the clinical orchestrator.
          </div>
        )}
      </div>

      {selectedDoc && (
        <EmergencyBreakGlassModal
          isOpen={showBreakGlassModal}
          onClose={() => setShowBreakGlassModal(false)}
          patientId={selectedDoc.patient_id}
          docTitle={selectedDoc.title}
          docType={selectedDoc.doc_type}
          submitting={reviewing}
          onConfirm={handleEmergencyConfirm}
        />
      )}
    </div>
  );
};

