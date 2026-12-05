import React, { useEffect, useState } from 'react';
import { User, DashboardStats, ClinicalDocument, DepartmentAlert, AuditLog } from '../types';
import { api } from '../services/api';
import {
  Users, FileText, AlertTriangle, ShieldCheck,
  CheckCircle2, Clock, Activity, FileSpreadsheet, Sparkles, Siren, Lock, History
} from 'lucide-react';
import { NavTab } from '../components/Sidebar';

interface DashboardPageProps {
  user: User;
  onNavigate: (tab: NavTab) => void;
  dbRevision?: number;
}

const parseAuditJson = (raw?: string | null): Record<string, any> => {
  if (!raw) return {};
  try {
    return JSON.parse(raw);
  } catch {
    return {};
  }
};

export const DashboardPage: React.FC<DashboardPageProps> = ({ user, onNavigate, dbRevision = 0 }) => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [pendingDocs, setPendingDocs] = useState<ClinicalDocument[]>([]);
  const [recentAlerts, setRecentAlerts] = useState<DepartmentAlert[]>([]);
  const [emergencyAuditLogs, setEmergencyAuditLogs] = useState<AuditLog[]>([]);
  const [cosignedDocIds, setCosignedDocIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadDashboardData();
  }, [user, dbRevision]);

  const loadDashboardData = async () => {
    setLoading(true);
    try {
      if (user.role !== 'Patient') {
        const metrics = await api.dashboard.getMetrics();
        setStats(metrics);

        const docs = await api.documents.list();
        setPendingDocs(docs.filter(d => d.validation_status === 'Pending Doctor Review').slice(0, 5));

        const alerts = await api.alerts.list({ status_filter: 'Open' });
        setRecentAlerts(alerts.slice(0, 5));

        if (['Paramedic', 'Doctor', 'Hospital Administrator'].includes(user.role)) {
          const auditEntries = await api.audit.list({ limit: 80 }).catch(() => [] as AuditLog[]);
          setEmergencyAuditLogs(
            auditEntries.filter(
              (a) =>
                a.action === 'EMERGENCY_DOCUMENT_ISSUED' ||
                a.action === 'EMERGENCY_OVERRIDE_DENIED'
            )
          );
          const cosignedIds = new Set<string>(
            auditEntries
              .filter((a) => a.action === 'EMERGENCY_OVERRIDE_COSIGNED' && a.entity_id)
              .map((a) => String(a.entity_id))
          );
          setCosignedDocIds(cosignedIds);
        }
      } else {
        const docs = await api.documents.list();
        setPendingDocs(docs.slice(0, 5));
      }
    } catch (err) {
      console.error('Failed to load dashboard data:', err);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div style={{ padding: '32px', textAlign: 'center', color: 'var(--secondary-text)' }}>
        Loading clinical dashboard...
      </div>
    );
  }

  return (
    <div style={{ padding: '24px', maxWidth: '1300px', margin: '0 auto' }}>
      {/* Header bar */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        marginBottom: '20px'
      }}>
        <div>
          <h2 style={{ fontSize: '20px', fontWeight: 700, color: 'var(--primary-navy)' }}>
            {user.role} Dashboard
          </h2>
          <p style={{ fontSize: '13px', color: 'var(--secondary-text)', marginTop: '2px' }}>
            {user.full_name} • {user.department || 'Clinical Operations'}
          </p>
        </div>

        <div style={{ display: 'flex', gap: '10px' }}>
          {user.role === 'Doctor' && (
            <button onClick={() => onNavigate('documents')} className="btn-primary">
              <FileText size={16} />
              <span>Generate / Review Document</span>
            </button>
          )}
          {user.role === 'Paramedic' && (
            <button onClick={() => onNavigate('documents')} className="btn-primary">
              <FileText size={16} />
              <span>Draft EMS Handover Docs</span>
            </button>
          )}
          {user.role !== 'Patient' && (
            <button onClick={() => onNavigate('uploads')} className="btn-clinical">
              <FileSpreadsheet size={16} />
              <span>Update Hospital Database</span>
            </button>
          )}
        </div>
      </div>

      {/* KPI Cards Grid */}
      {stats && (
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
          gap: '16px',
          marginBottom: '24px'
        }}>
          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: 'var(--secondary-text)', fontSize: '12px', fontWeight: 600 }}>
              <span>Unified Patients</span>
              <Users size={18} color="var(--primary-teal)" />
            </div>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--primary-navy)', marginTop: '6px' }}>
              {stats.total_patients}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '4px' }}>
              8 Connected Departments
            </div>
          </div>

          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: 'var(--secondary-text)', fontSize: '12px', fontWeight: 600 }}>
              <span>Clinical Documents</span>
              <FileText size={18} color="var(--clinical-blue)" />
            </div>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--primary-navy)', marginTop: '6px' }}>
              {stats.documents_generated}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '4px' }}>
              {stats.documents_approved} Approved • {stats.documents_pending_review} Pending
            </div>
          </div>

          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: 'var(--secondary-text)', fontSize: '12px', fontWeight: 600 }}>
              <span>Data Ingestion</span>
              <FileSpreadsheet size={18} color="var(--accent-gold)" />
            </div>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--primary-navy)', marginTop: '6px' }}>
              {stats.data_ingestion_files}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '4px' }}>
              Automated PDF & File Updates
            </div>
          </div>

          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', color: 'var(--secondary-text)', fontSize: '12px', fontWeight: 600 }}>
              <span>Emergency &amp; EMS</span>
              <Siren size={18} color="var(--alert-red)" />
            </div>
            <div style={{ fontSize: '24px', fontWeight: 800, color: 'var(--primary-navy)', marginTop: '6px' }}>
              {stats.emergency_documents_issued || 0}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--secondary-text)', marginTop: '4px' }}>
              Break-Glass Logged • Doctor Co-Sign Tracked
            </div>
          </div>
        </div>
      )}

      {/* Paramedic Safe EMS Protocol & Live Break-Glass Accountability Panel */}
      {user.role === 'Paramedic' && (
        <div className="card" style={{ marginBottom: '22px', borderLeft: '4px solid #EA580C', backgroundColor: '#FFFCF9' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', flexWrap: 'wrap', gap: '10px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Lock size={18} color="#EA580C" />
              <div>
                <h3 style={{ fontSize: '15px', fontWeight: 800, color: 'var(--primary-navy)' }}>
                  Paramedic EMS Safe Protocol &amp; Live Emergency Override Log
                </h3>
                <p style={{ fontSize: '12px', color: 'var(--secondary-text)' }}>
                  Every Break-Glass Emergency Direct Issue immediately updates your immutable audit logs and alerts the Attending Physician for post-hoc co-sign.
                </p>
              </div>
            </div>
            <button onClick={() => onNavigate('audit')} className="btn-secondary" style={{ fontSize: '12px', padding: '6px 12px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <History size={14} />
              <span>Open Full Audit Trail</span>
            </button>
          </div>

          {/* 3-Step Easy Measure Guide */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '10px', marginBottom: '14px' }}>
            <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: '#F0F9FF', border: '1px solid #BAE6FD', fontSize: '12px' }}>
              <strong style={{ color: '#0369A1' }}>1. Draft &amp; Edit Handovers Safely</strong>
              <div style={{ color: '#334155', marginTop: '2px' }}>
                Paramedics draft <em>Clinical Summary</em>, <em>Patient Visit Summary</em>, and <em>Patient Timeline</em> — always staged safely in <strong>Pending Doctor Review</strong>.
              </div>
            </div>
            <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: '#F8FAFC', border: '1px solid #CBD5E1', fontSize: '12px' }}>
              <strong style={{ color: '#0F172A' }}>2. Locked Physician Controls</strong>
              <div style={{ color: '#334155', marginTop: '2px' }}>
                Final <em>Discharge Summary</em>, <em>Medication</em>, <em>Lab</em> orders &amp; already-Approved charts stay locked against EMS override.
              </div>
            </div>
            <div style={{ padding: '10px 12px', borderRadius: '8px', backgroundColor: '#FFF7ED', border: '1px solid #FED7AA', fontSize: '12px' }}>
              <strong style={{ color: '#9A3412' }}>3. Break-Glass Guarded Lock</strong>
              <div style={{ color: '#334155', marginTop: '2px' }}>
                Emergency button stays locked until you confirm Triage Code + 15-char Reason + Patient ID + EMS PIN (<code>9110</code>) — auto-logged below.
              </div>
            </div>
          </div>

          {/* Live Break-Glass Audit History Table */}
          {emergencyAuditLogs.length === 0 ? (
            <div style={{ padding: '14px', textAlign: 'center', borderRadius: '6px', backgroundColor: '#FFFFFF', border: '1px dashed #CBD5E1', fontSize: '12.5px', color: 'var(--secondary-text)' }}>
              No Break-Glass Emergency Direct Issues logged in your account yet. Routine drafts safely await Doctor review.
            </div>
          ) : (
            <div className="table-container" style={{ backgroundColor: '#FFFFFF' }}>
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Event Type</th>
                    <th>Patient</th>
                    <th>Condition &amp; Field Reason</th>
                    <th>Doctor Co-Sign Status</th>
                  </tr>
                </thead>
                <tbody>
                  {emergencyAuditLogs.slice(0, 6).map((log) => {
                    const d = parseAuditJson(log.details_json);
                    const isDenied = log.action === 'EMERGENCY_OVERRIDE_DENIED';
                    const docIdKey = String(d.document_id || log.entity_id || '');
                    const isCosigned = !isDenied && cosignedDocIds.has(docIdKey);
                    return (
                      <tr key={log.id}>
                        <td style={{ fontSize: '11.5px', whiteSpace: 'nowrap' }}>
                          {new Date(log.timestamp).toLocaleString()}
                        </td>
                        <td>
                          <span className={`badge ${isDenied ? 'badge-error' : 'badge-warning'}`}>
                            {isDenied ? 'Override Blocked' : 'Emergency Issued'}
                          </span>
                        </td>
                        <td style={{ fontWeight: 700 }}>{d.patient_id || log.entity_id || '—'}</td>
                        <td style={{ fontSize: '12px', maxWidth: '340px' }}>
                          {isDenied ? (
                            <span style={{ color: '#B91C1C' }}>{d.denial_reason || log.action}</span>
                          ) : (
                            <span>
                              <strong>{d.emergency_category || 'Acute Triage'}</strong>: {d.emergency_override || d.notes}
                            </span>
                          )}
                        </td>
                        <td>
                          {isDenied ? (
                            <span className="badge badge-info">Security Guard Logged</span>
                          ) : isCosigned ? (
                            <span className="badge badge-success">Doctor Co-Signed</span>
                          ) : (
                            <span className="badge badge-warning">Pending Physician Co-Sign</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Doctor / Admin Alert Bar when Paramedic Break-Glass Overrides Await Co-Sign */}
      {['Doctor', 'Hospital Administrator'].includes(user.role) &&
        emergencyAuditLogs.some(
          (l) => l.action === 'EMERGENCY_DOCUMENT_ISSUED' && !cosignedDocIds.has(String(parseAuditJson(l.details_json).document_id || l.entity_id || ''))
        ) && (
          <div
            className="card"
            style={{
              marginBottom: '20px',
              backgroundColor: '#FEF2F2',
              border: '1px solid #FCA5A5',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '14px',
              flexWrap: 'wrap',
            }}
          >
            <div style={{ fontSize: '13px', color: '#991B1B' }}>
              <strong>🚨 Paramedic Break-Glass Override Alert:</strong> One or more EMS emergency documents were direct-issued and require Attending Physician verification/co-sign.
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button onClick={() => onNavigate('documents')} className="btn-primary" style={{ padding: '7px 14px', fontSize: '12px', backgroundColor: '#DC2626' }}>
                Co-Sign in Clinical Documents
              </button>
              <button onClick={() => onNavigate('audit')} className="btn-secondary" style={{ padding: '7px 14px', fontSize: '12px' }}>
                Inspect Emergency Logs
              </button>
            </div>
          </div>
        )}

      {/* Main Grid: Pending Doctor Reviews + Department Alerts */}
      <div style={{ display: 'grid', gridTemplateColumns: user.role === 'Patient' ? '1fr' : '1.3fr 1fr', gap: '20px' }}>
        {/* Section 1: Documents Awaiting Review or Approved Summaries */}
        <div className="card">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
            <h3 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
              {user.role === 'Doctor' ? 'Documents Awaiting Physician Review' : user.role === 'Paramedic' ? 'Emergency Clinical Documents' : 'Recent Clinical Documents'}
            </h3>
            <button onClick={() => onNavigate('documents')} className="btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
              View All
            </button>
          </div>

          {pendingDocs.length === 0 ? (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--secondary-text)', fontSize: '13px' }}>
              No pending documents. All clinical records reviewed.
            </div>
          ) : (
            <div className="table-container">
              <table>
                <thead>
                  <tr>
                    <th>Patient</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Date</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingDocs.map((doc) => (
                    <tr key={doc.id}>
                      <td style={{ fontWeight: 600 }}>{doc.patient_id}</td>
                      <td>{doc.doc_type}</td>
                      <td>
                        <span className={`badge ${
                          doc.validation_status === 'Approved' ? 'badge-success' :
                          doc.validation_status === 'Validation Failed' ? 'badge-error' :
                          'badge-warning'
                        }`}>
                          {doc.validation_status}
                        </span>
                      </td>
                      <td style={{ fontSize: '12px', color: 'var(--secondary-text)' }}>
                        {new Date(doc.created_at).toLocaleDateString()}
                      </td>
                      <td>
                        <button
                          onClick={() => onNavigate('documents')}
                          className="btn-secondary"
                          style={{ padding: '4px 8px', fontSize: '11.5px' }}
                        >
                          Review
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Section 2: Department Alerts or Patient Info */}
        {user.role !== 'Patient' ? (
          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px' }}>
              <h3 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                Department Discrepancy Alerts
              </h3>
              <button onClick={() => onNavigate('alerts')} className="btn-secondary" style={{ padding: '4px 10px', fontSize: '12px' }}>
                View All ({recentAlerts.length})
              </button>
            </div>

            {recentAlerts.length === 0 ? (
              <div style={{ padding: '24px', textAlign: 'center', color: 'var(--secondary-text)', fontSize: '13px' }}>
                No active discrepancies detected across departments.
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {recentAlerts.map((alert) => (
                  <div
                    key={alert.id}
                    style={{
                      padding: '10px 12px',
                      borderRadius: 'var(--radius-sm)',
                      border: '1px solid var(--border)',
                      backgroundColor: '#FFFFFF',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px'
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--primary-navy)' }}>
                        {alert.department} • {alert.patient_id}
                      </span>
                      <span className={`badge ${
                        alert.priority === 'Critical' ? 'badge-error' :
                        alert.priority === 'High' ? 'badge-warning' :
                        'badge-info'
                      }`}>
                        {alert.priority}
                      </span>
                    </div>
                    <p style={{ fontSize: '12px', color: 'var(--primary-text)', lineHeight: 1.3 }}>
                      {alert.description}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="card">
            <h3 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '12px' }}>
              My Patient Record Status
            </h3>
            <p style={{ fontSize: '13px', color: 'var(--secondary-text)', lineHeight: 1.5 }}>
              Your record is continuously reconciled across Registration, Laboratory, Pharmacy, Nursing, and Radiology.
            </p>
            <div style={{ marginTop: '16px' }}>
              <button onClick={() => onNavigate('patients')} className="btn-primary" style={{ fontSize: '12px' }}>
                View Full Health Summary
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Department Ingestion Breakdown */}
      {stats && stats.records_by_department && (
        <div className="card" style={{ marginTop: '20px' }}>
          <h4 style={{ fontSize: '13.5px', fontWeight: 700, color: 'var(--primary-navy)', marginBottom: '12px' }}>
            Connected Department Records Breakdown
          </h4>
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
            gap: '12px'
          }}>
            {Object.entries(stats.records_by_department).map(([dept, count]) => (
              <div
                key={dept}
                style={{
                  padding: '10px 12px',
                  backgroundColor: '#F8FAFC',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  textAlign: 'center'
                }}
              >
                <div style={{ fontSize: '11px', color: 'var(--secondary-text)', fontWeight: 600, textTransform: 'uppercase' }}>
                  {dept}
                </div>
                <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--primary-navy)', marginTop: '4px' }}>
                  {count}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
