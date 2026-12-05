import React, { useState, useEffect } from 'react';
import { ShieldAlert, Lock, CheckCircle2, AlertTriangle, X, HeartPulse } from 'lucide-react';

export const EMS_ALLOWED_DOC_TYPES = [
  'Clinical Summary',
  'Patient Visit Summary',
  'Patient Timeline',
];

export const EMERGENCY_TRIAGE_CATEGORIES = [
  {
    id: 'Cardiac Arrest / Code Blue',
    label: 'Cardiac Arrest / Code Blue',
    hint: 'CPR, VF/VT, acute STEMI arrest',
  },
  {
    id: 'Acute Respiratory Failure / Airway',
    label: 'Acute Respiratory / Airway',
    hint: 'Severe hypoxia, intubation, status asthmaticus',
  },
  {
    id: 'Severe Trauma / Hemorrhage',
    label: 'Severe Trauma / Hemorrhage',
    hint: 'Polytrauma, hemorrhagic shock, emergency OR',
  },
  {
    id: 'Stroke / Neuro Emergency',
    label: 'Stroke / Neuro Emergency',
    hint: 'Acute FAST+ stroke, status epilepticus',
  },
  {
    id: 'Anaphylaxis / Septic Shock',
    label: 'Anaphylaxis / Septic Shock',
    hint: 'Refractory shock, anaphylactic airway edema',
  },
];

export interface BreakGlassSubmitPayload {
  emergency_category: string;
  emergency_override_reason: string;
  patient_id_confirm: string;
  emergency_pin: string;
  field_vitals?: string;
}

interface EmergencyBreakGlassModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId: string;
  docTitle: string;
  docType: string;
  submitting: boolean;
  onConfirm: (payload: BreakGlassSubmitPayload) => Promise<void>;
}

export const EmergencyBreakGlassModal: React.FC<EmergencyBreakGlassModalProps> = ({
  isOpen,
  onClose,
  patientId,
  docTitle,
  docType,
  submitting,
  onConfirm,
}) => {
  const [category, setCategory] = useState('');
  const [reason, setReason] = useState('');
  const [fieldVitals, setFieldVitals] = useState('');
  const [patientIdConfirm, setPatientIdConfirm] = useState('');
  const [pinInput, setPinInput] = useState('');
  const [attested, setAttested] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (isOpen) {
      setCategory('');
      setReason('');
      setFieldVitals('');
      setPatientIdConfirm('');
      setPinInput('');
      setAttested(false);
      setErrorMsg(null);
    }
  }, [isOpen, patientId, docTitle]);

  if (!isOpen) return null;

  const trimmedReason = reason.trim();
  const matchesPatient = patientIdConfirm.trim().toUpperCase() === patientId.trim().toUpperCase();
  const pinEntered = pinInput.trim().length >= 4;
  const canSubmit =
    Boolean(category) &&
    trimmedReason.length >= 15 &&
    matchesPatient &&
    pinEntered &&
    attested &&
    !submitting;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!category) {
      setErrorMsg('Step 1: Select an acute life-critical condition.');
      return;
    }
    if (trimmedReason.length < 15) {
      setErrorMsg('Step 2: Enter at least 15 characters explaining why physician wait is unsafe.');
      return;
    }
    if (!matchesPatient) {
      setErrorMsg(`Step 3: Type exact Patient ID "${patientId}" to confirm right-patient handover.`);
      return;
    }
    if (!attested) {
      setErrorMsg('Step 3: Confirm the audit accountability attestation checkbox.');
      return;
    }

    try {
      await onConfirm({
        emergency_category: category,
        emergency_override_reason: trimmedReason,
        patient_id_confirm: patientIdConfirm.trim().toUpperCase(),
        emergency_pin: pinInput.trim(),
        field_vitals: fieldVitals.trim() || undefined,
      });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Break-Glass verification failed.');
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        backgroundColor: 'rgba(15, 23, 42, 0.7)',
        backdropFilter: 'blur(3px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1200,
        padding: '16px',
      }}
    >
      <div
        className="card"
        style={{
          width: '660px',
          maxWidth: '100%',
          maxHeight: '92vh',
          display: 'flex',
          flexDirection: 'column',
          padding: 0,
          overflow: 'hidden',
          border: '2px solid #EA580C',
        }}
      >
        {/* Header */}
        <div
          style={{
            padding: '16px 22px',
            backgroundColor: '#7C2D12',
            color: '#FFFFFF',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
            <ShieldAlert size={22} color="#FDBA74" style={{ flexShrink: 0, marginTop: '2px' }} />
            <div>
              <div style={{ fontSize: '15.5px', fontWeight: 800 }}>
                EMS Break-Glass Emergency Safety Gate
              </div>
              <div style={{ fontSize: '12px', color: '#FED7AA', marginTop: '2px', lineHeight: 1.4 }}>
                Use ONLY when waiting for Physician approval risks patient life. Every Break-Glass issuance
                updates the permanent Audit Trail and sends a Critical Physician Co-Sign Alert.
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: '#FED7AA',
              cursor: 'pointer',
              padding: '2px',
            }}
          >
            <X size={20} />
          </button>
        </div>

        {/* Form Body */}
        <form
          onSubmit={handleSubmit}
          style={{
            padding: '20px 22px',
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px',
          }}
        >
          {/* Context Pill */}
          <div
            style={{
              padding: '10px 14px',
              backgroundColor: '#FFF7ED',
              border: '1px solid #FED7AA',
              borderRadius: '8px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              fontSize: '12.5px',
              color: '#9A3412',
            }}
          >
            <div>
              <strong>Target Document:</strong> {docTitle} ({docType})
            </div>
            <span
              style={{
                padding: '2px 8px',
                borderRadius: '10px',
                backgroundColor: '#FFEDD5',
                fontWeight: 800,
              }}
            >
              Patient: {patientId}
            </span>
          </div>

          {errorMsg && (
            <div
              style={{
                padding: '10px 12px',
                backgroundColor: '#FEF2F2',
                border: '1px solid #FECACA',
                borderRadius: '6px',
                color: '#B91C1C',
                fontSize: '12.5px',
                fontWeight: 600,
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              <AlertTriangle size={16} />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Step 1: Life-Critical Category */}
          <div>
            <div style={{ fontSize: '12.5px', fontWeight: 800, color: 'var(--primary-navy)', marginBottom: '8px' }}>
              Step 1 of 3 — Select Active Life-Critical Condition (Mandatory)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))', gap: '8px' }}>
              {EMERGENCY_TRIAGE_CATEGORIES.map((item) => {
                const selected = category === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setCategory(item.id)}
                    style={{
                      textAlign: 'left',
                      padding: '8px 10px',
                      borderRadius: '8px',
                      border: selected ? '2px solid #EA580C' : '1px solid var(--border)',
                      backgroundColor: selected ? '#FFF7ED' : '#FFFFFF',
                      cursor: 'pointer',
                    }}
                  >
                    <div style={{ fontSize: '12px', fontWeight: 700, color: selected ? '#9A3412' : 'var(--primary-navy)' }}>
                      {item.label}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '2px' }}>
                      {item.hint}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Step 2: Clinical Justification + Field Vitals */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <label style={{ fontSize: '12.5px', fontWeight: 800, color: 'var(--primary-navy)' }}>
                Step 2 of 3 — Field Justification (Minimum 15 characters, No Default Text)
              </label>
              <span
                style={{
                  fontSize: '11px',
                  fontWeight: 700,
                  color: trimmedReason.length >= 15 ? '#059669' : '#D97706',
                }}
              >
                {trimmedReason.length} / 15 min chars
              </span>
            </div>
            <textarea
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Example: Ambulance handover for severe hypoxia (SpO2 79%) — immediate ER triage team needs active summary before doctor arrives."
              style={{
                width: '100%',
                padding: '9px 11px',
                borderRadius: '6px',
                border: '1px solid var(--border)',
                fontSize: '12.5px',
                resize: 'vertical',
              }}
            />

            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <HeartPulse size={15} color="#EA580C" />
              <input
                type="text"
                value={fieldVitals}
                onChange={(e) => setFieldVitals(e.target.value)}
                placeholder="Optional Field Vitals Snapshot (e.g. BP 82/50, SpO2 84%, HR 132 bpm)"
                style={{
                  flex: 1,
                  padding: '7px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border)',
                  fontSize: '12px',
                }}
              />
            </div>
          </div>

          {/* Step 3: Two-Factor Lock + Accountability Attestation */}
          <div
            style={{
              padding: '12px 14px',
              backgroundColor: '#F8FAFC',
              border: '1px solid #CBD5E1',
              borderRadius: '8px',
              display: 'flex',
              flexDirection: 'column',
              gap: '10px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '6px' }}>
              <span style={{ fontSize: '12.5px', fontWeight: 800, color: 'var(--primary-navy)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Lock size={14} color="#EA580C" />
                Step 3 of 3 — Intentional Verification Lock (Stops Accidental Overrides)
              </span>
              <span
                style={{
                  fontSize: '11px',
                  fontWeight: 700,
                  padding: '2px 8px',
                  borderRadius: '6px',
                  backgroundColor: '#EFF6FF',
                  color: '#1D4ED8',
                  border: '1px solid #BFDBFE',
                }}
              >
                Hospital EMS Demo PIN: 9110
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '11.5px', fontWeight: 600, marginBottom: '4px' }}>
                  Re-type Patient ID (<strong>{patientId}</strong>)
                </label>
                <input
                  type="text"
                  value={patientIdConfirm}
                  onChange={(e) => setPatientIdConfirm(e.target.value)}
                  placeholder={`Type ${patientId}`}
                  style={{
                    width: '100%',
                    padding: '7px 10px',
                    borderRadius: '6px',
                    border: `1px solid ${matchesPatient ? '#10B981' : 'var(--border)'}`,
                    fontSize: '12.5px',
                    fontFamily: 'monospace',
                  }}
                />
              </div>
              <div>
                <label style={{ display: 'block', fontSize: '11.5px', fontWeight: 600, marginBottom: '4px' }}>
                  Enter 4-Digit EMS Break-Glass PIN
                </label>
                <input
                  type="password"
                  maxLength={8}
                  value={pinInput}
                  onChange={(e) => setPinInput(e.target.value)}
                  placeholder="Enter EMS PIN (9110)"
                  style={{
                    width: '100%',
                    padding: '7px 10px',
                    borderRadius: '6px',
                    border: '1px solid var(--border)',
                    fontSize: '12.5px',
                    fontFamily: 'monospace',
                  }}
                />
              </div>
            </div>

            <label
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: '8px',
                fontSize: '12px',
                color: '#1E293B',
                cursor: 'pointer',
                lineHeight: 1.4,
              }}
            >
              <input
                type="checkbox"
                checked={attested}
                onChange={(e) => setAttested(e.target.checked)}
                style={{ marginTop: '3px' }}
              />
              <span>
                I confirm this is a genuine life-critical emergency. I understand my identity, triage justification,
                and timestamp will be permanently recorded in the <strong>Audit Trail</strong> and flagged for{' '}
                <strong>Attending Doctor Co-Sign</strong>.
              </span>
            </label>
          </div>

          {/* Actions */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', paddingTop: '4px' }}>
            <button
              type="button"
              onClick={onClose}
              className="btn-secondary"
              style={{ padding: '8px 16px', fontSize: '12.5px' }}
            >
              Cancel (Keep Pending Doctor Review)
            </button>
            <button
              type="submit"
              disabled={!canSubmit}
              className="btn-primary"
              style={{
                padding: '8px 18px',
                fontSize: '12.5px',
                backgroundColor: canSubmit ? '#DC2626' : '#94A3B8',
                borderColor: canSubmit ? '#B91C1C' : '#94A3B8',
                cursor: canSubmit ? 'pointer' : 'not-allowed',
              }}
            >
              <CheckCircle2 size={15} />
              <span>{submitting ? 'Logging Audit & Issuing...' : 'Confirm Break-Glass & Log Audit'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
