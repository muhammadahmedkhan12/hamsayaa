import React, { useState, useEffect } from 'react';
import {
  Car,
  Camera,
  Plus,
  FileSpreadsheet,
  Search,
  RefreshCw,
  Clock,
  AlertTriangle,
  CheckCircle2,
  ShieldAlert,
  X,
  UploadCloud,
  LogOut,
  Sparkles,
  UserCheck,
  UserX,
  ShieldCheck,
  Shield,
  User,
  Calendar,
  Trash2,
  Eye
} from 'lucide-react';
import {
  fetchVehicleLogs,
  createVehicleLogApi,
  simulateCameraEventApi,
  markVehicleExitApi,
  bulkImportVehiclesApi,
  fetchVisitorPasses,
  createVisitorPassApi,
  verifyVisitorPassApi,
  deleteVisitorPassApi,
  fetchResidents
} from '../services/api';

export default function Vehicles() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedTab, setSelectedTab] = useState('all');

  // Gate Passes State
  const [passes, setPasses] = useState([]);
  const [passesLoading, setPassesLoading] = useState(false);
  const [residents, setResidents] = useState([]);
  const [showCreatePassModal, setShowCreatePassModal] = useState(false);
  const [showVerifyPassModal, setShowVerifyPassModal] = useState(false);
  const [verifyCode, setVerifyCode] = useState('');
  const [verifyResult, setVerifyResult] = useState(null);
  const [verifying, setVerifying] = useState(false);
  const [passFormData, setPassFormData] = useState({
    visitor_name: '',
    visitor_cnic: '',
    vehicle_plate: '',
    resident_id: '',
    validity_hours: 4,
  });
  const [passSubmitting, setPassSubmitting] = useState(false);
  const [passFormError, setPassFormError] = useState('');

  // Modals
  const [showManualModal, setShowManualModal] = useState(false);
  const [showCameraSimModal, setShowCameraSimModal] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);

  // Form States
  const [manualPlate, setManualPlate] = useState('');
  const [cameraPlate, setCameraPlate] = useState('KHI-1234');
  const [cameraId, setCameraId] = useState('Gate-1-Entrance');
  const [importFile, setImportFile] = useState(null);

  const [submitting, setSubmitting] = useState(false);
  const [feedbackMsg, setFeedbackMsg] = useState('');

  // Initial Load
  useEffect(() => {
    loadLogs();
  }, []);

  const loadLogs = async () => {
    setLoading(true);
    const data = await fetchVehicleLogs();
    setLogs(data || []);
    setLoading(false);
  };

  // Gate Passes Functions
  const loadPasses = async () => {
    setPassesLoading(true);
    try {
      const [passesData, residentsData] = await Promise.all([
        fetchVisitorPasses(),
        fetchResidents()
      ]);
      setPasses(passesData);
      setResidents(residentsData);
    } catch (err) {
      console.error('Failed to load gate passes:', err);
    } finally {
      setPassesLoading(false);
    }
  };

  const handleCreatePass = async (e) => {
    e.preventDefault();
    setPassFormError('');
    setPassSubmitting(true);

    if (!passFormData.visitor_name || !passFormData.visitor_cnic || !passFormData.resident_id) {
      setPassFormError('Visitor name, CNIC, and resident are required');
      setPassSubmitting(false);
      return;
    }

    const result = await createVisitorPassApi(passFormData);
    if (result.status === 'success') {
      setShowCreatePassModal(false);
      resetPassForm();
      loadPasses();
      setFeedbackMsg(`Visitor pass ${result.pass.pass_code} created for ${result.pass.visitor_name}`);
      setTimeout(() => setFeedbackMsg(''), 4000);
    } else {
      setPassFormError(result.message || 'Failed to create pass');
    }
    setPassSubmitting(false);
  };

  const resetPassForm = () => {
    setPassFormData({
      visitor_name: '',
      visitor_cnic: '',
      vehicle_plate: '',
      resident_id: '',
      validity_hours: 4,
    });
    setPassFormError('');
  };

  const handleDeletePass = async (passId) => {
    if (!window.confirm('Cancel this visitor pass?')) return;
    const result = await deleteVisitorPassApi(passId);
    if (result.status === 'success') {
      loadPasses();
      setFeedbackMsg('Visitor pass cancelled');
      setTimeout(() => setFeedbackMsg(''), 4000);
    } else {
      setFeedbackMsg('Failed to cancel pass: ' + (result.message || 'Unknown error'));
      setTimeout(() => setFeedbackMsg(''), 4000);
    }
  };

  const handleVerifyPass = async () => {
    if (!verifyCode.trim()) return;
    setVerifying(true);
    setVerifyResult(null);
    const result = await verifyVisitorPassApi(verifyCode.trim().toUpperCase());
    setVerifyResult(result);
    setVerifying(false);
  };

  const getPassStatusBadge = (pass) => {
    const now = new Date();
    const validFrom = pass.valid_from ? new Date(pass.valid_from) : null;
    const validUntil = pass.valid_until ? new Date(pass.valid_until) : null;
    
    if (!validFrom || !validUntil) return { label: 'Unknown', class: 'bg-slate-100 text-slate-600', icon: null };
    if (now < validFrom) return { label: 'Upcoming', class: 'bg-blue-50 text-blue-700 border-blue-200', icon: Calendar };
    if (now > validUntil) return { label: 'Expired', class: 'bg-rose-50 text-rose-700 border-rose-200', icon: AlertTriangle };
    return { label: 'Active', class: 'bg-emerald-50 text-emerald-700 border-emerald-200', icon: CheckCircle2 };
  };

  const formatDateTime = (isoString) => {
    if (!isoString) return 'N/A';
    const date = new Date(isoString);
    return date.toLocaleString('en-PK', { 
      day: '2-digit', 
      month: 'short', 
      year: 'numeric', 
      hour: '2-digit', 
      minute: '2-digit',
      hour12: true 
    });
  };

  // Initial Load
  useEffect(() => {
    loadLogs();
    loadPasses();
  }, []);
  const insideCount = logs.filter(l => l.is_inside).length;
  const residentsInside = logs.filter(l => l.is_inside && l.is_registered).length;
  const overstayCount = logs.filter(l => l.is_inside && l.is_flagged_overstay).length;

  // Filtered Logs
  const filteredLogs = logs.filter((log) => {
    const q = searchQuery.toLowerCase();
    const plate = (log.vehicle_plate || '').toLowerCase();
    const resName = (log.resident_name || '').toLowerCase();
    const resUnit = (log.resident_unit || '').toLowerCase();
    const matchesQuery = plate.includes(q) || resName.includes(q) || resUnit.includes(q);

    let matchesTab = true;
    if (selectedTab === 'inside') matchesTab = log.is_inside;
    else if (selectedTab === 'overstay') matchesTab = log.is_inside && log.is_flagged_overstay;
    else if (selectedTab === 'residents') matchesTab = log.is_registered;
    else if (selectedTab === 'visitors') matchesTab = !log.is_registered;
    else if (selectedTab === 'passes') matchesTab = false; // passes tab shows passes, not logs

    return matchesQuery && matchesTab;
  });

  // Handle Manual Log Submit
  const handleManualSubmit = async (e) => {
    e.preventDefault();
    if (!manualPlate) return;
    setSubmitting(true);

    const cleanPlate = manualPlate.trim().toUpperCase();
    const res = await createVehicleLogApi({ vehicle_plate: cleanPlate, source: 'manual' });
    if (res && res.log) {
      setLogs((prev) => [res.log, ...prev]);
      setShowManualModal(false);
      setManualPlate('');
      setFeedbackMsg(`Vehicle ${cleanPlate} logged at entrance.`);
      setTimeout(() => setFeedbackMsg(''), 4000);
    }
    setSubmitting(false);
  };

  // Handle Camera Simulator Trigger
  const handleCameraSimulate = async (e) => {
    e.preventDefault();
    if (!cameraPlate) return;
    setSubmitting(true);

    const cleanPlate = cameraPlate.trim().toUpperCase();
    const res = await simulateCameraEventApi(cleanPlate, cameraId);
    if (res && res.log) {
      setLogs((prev) => [res.log, ...prev]);
      setShowCameraSimModal(false);
      setFeedbackMsg(`📷 ANPR Camera [${cameraId}] detected and logged ${cleanPlate}!`);
      setTimeout(() => setFeedbackMsg(''), 4000);
    }
    setSubmitting(false);
  };

  // Handle Mark Exit
  const handleMarkExit = async (logId, plate) => {
    await markVehicleExitApi(logId);
    setLogs((prev) =>
      prev.map((l) =>
        l.id === logId
          ? { ...l, exit_time: new Date().toISOString(), is_inside: false, is_flagged_overstay: false }
          : l
      )
    );
    setFeedbackMsg(`Vehicle ${plate} marked exited complex.`);
    setTimeout(() => setFeedbackMsg(''), 4000);
  };

  // Handle Bulk Import
  const handleBulkImport = async (e) => {
    e.preventDefault();
    if (!importFile) return;
    setSubmitting(true);

    const fd = new FormData();
    fd.append('file', importFile);

    const res = await bulkImportVehiclesApi(fd);
    if (res) {
      setShowImportModal(false);
      setImportFile(null);
      setFeedbackMsg(`Successfully imported vehicle log records!`);
      setTimeout(() => setFeedbackMsg(''), 4000);
      loadLogs();
    }
    setSubmitting(false);
  };

  // Helper for Duration inside format
  const formatDuration = (log) => {
    if (log.duration_minutes !== undefined && log.duration_minutes !== null) {
      const hours = Math.floor(log.duration_minutes / 60);
      const mins = log.duration_minutes % 60;
      if (hours > 0) return `${hours}h ${mins}m`;
      return `${mins} mins`;
    }
    return 'Just entered';
  };

  return (
    <div className="space-y-6">
      {/* Toast Feedback Notification */}
      {feedbackMsg && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold rounded-lg flex items-center justify-between shadow-sm animate-fade-in">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            <span>{feedbackMsg}</span>
          </div>
          <button onClick={() => setFeedbackMsg('')} className="text-emerald-600 hover:text-emerald-900">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-navy tracking-tight">Gate & Vehicle Entry Logs</h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Track residential and visitor vehicle access, flag overstay risks, and log gate entries.
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={loadLogs}
            className="px-3 py-2 bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 font-medium text-xs rounded-lg shadow-xs transition-colors flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>

          <button
            onClick={() => setShowCameraSimModal(true)}
            className="px-3 py-2 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 border border-indigo-200 font-medium text-xs rounded-lg shadow-xs transition-colors flex items-center gap-1.5"
            title="Simulate ANPR camera hardware trigger"
          >
            <Camera className="w-3.5 h-3.5 text-indigo-600" /> Simulate Camera ANPR
          </button>

          <button
            onClick={() => setShowImportModal(true)}
            className="px-3 py-2 bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 font-medium text-xs rounded-lg shadow-xs transition-colors flex items-center gap-1.5"
          >
            <FileSpreadsheet className="w-3.5 h-3.5 text-slate-600" /> Import Excel/CSV
          </button>

          <button
            onClick={() => setShowVerifyPassModal(true)}
            className="px-3 py-2 bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 font-medium text-xs rounded-lg shadow-xs transition-colors flex items-center gap-1.5"
            title="Verify visitor pass code at gate"
          >
            <Shield className="w-3.5 h-3.5 text-slate-600" /> Verify Pass
          </button>

          <button
            onClick={() => setShowManualModal(true)}
            className="px-3.5 py-2 bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" /> Log Vehicle Entry
          </button>
        </div>
      </div>

      {/* Metrics Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-lg border border-surface-border shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-slate-100 flex items-center justify-center text-navy shrink-0">
            <Car className="w-5 h-5 text-slate-700" />
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Total Entries Recorded</div>
            <div className="text-xl font-bold text-navy">{logs.length}</div>
          </div>
        </div>

        <div className="bg-white p-4 rounded-lg border border-surface-border shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-blue-50 flex items-center justify-center text-blue-600 shrink-0">
            <Clock className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Currently Inside</div>
            <div className="text-xl font-bold text-blue-700">{insideCount}</div>
          </div>
        </div>

        <div className="bg-white p-4 rounded-lg border border-surface-border shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-600 shrink-0">
            <UserCheck className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Registered Residents Inside</div>
            <div className="text-xl font-bold text-emerald-700">{residentsInside}</div>
          </div>
        </div>

        <div className="bg-white p-4 rounded-lg border border-surface-border shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-rose-50 flex items-center justify-center text-rose-600 shrink-0">
            <AlertTriangle className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Overstay Alerts (Risk)</div>
            <div className="text-xl font-bold text-rose-700">{overstayCount}</div>
          </div>
        </div>

        <div className="bg-white p-4 rounded-lg border border-surface-border shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-indigo-50 flex items-center justify-center text-indigo-600 shrink-0">
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Active Visitor Passes</div>
            <div className="text-xl font-bold text-indigo-700">
              {passes.filter(p => {
                const now = new Date();
                const vf = p.valid_from ? new Date(p.valid_from) : null;
                const vu = p.valid_until ? new Date(p.valid_until) : null;
                return vf && vu && vf <= now && vu >= now;
              }).length}
            </div>
          </div>
        </div>
      </div>

      {/* Filter Tabs & Search */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-2">
        <div className="flex items-center gap-1 overflow-x-auto">
          {[
            { id: 'all', label: 'All Gate Logs' },
            { id: 'inside', label: `Currently Inside (${insideCount})` },
            { id: 'overstay', label: `Overstay Alerts (${overstayCount})` },
            { id: 'residents', label: 'Registered Residents' },
            { id: 'visitors', label: 'Visitors & Guests' },
            { id: 'passes', label: `Visitor Passes (${passes.length})` }
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setSelectedTab(tab.id)}
              className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors whitespace-nowrap ${
                selectedTab === tab.id
                  ? 'bg-navy text-white shadow-sm'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 bg-white px-3 py-1.5 rounded-lg border border-slate-200 w-64 shadow-xs">
            <Search className="w-3.5 h-3.5 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search plate, unit, visitor..."
              className="bg-transparent text-xs text-slate-800 placeholder-slate-400 focus:outline-none w-full"
            />
          </div>
        </div>
      </div>

      {/* Vehicles Table */}
      <div className="bg-white rounded-lg border border-surface-border shadow-sm overflow-hidden">
        <div className="p-4 border-b border-surface-border bg-slate-50/50 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Car className="w-4 h-4 text-brand-500" />
            <h2 className="font-bold text-navy text-sm">Gate Entrance Records ({filteredLogs.length})</h2>
          </div>
          <span className="text-xs text-slate-500 font-medium">Automatic Plate Registration Check</span>
        </div>

        {loading ? (
          <div className="p-12 text-center text-slate-400 text-sm">Loading gate logs...</div>
        ) : filteredLogs.length === 0 ? (
          <div className="p-12 text-center text-slate-500 space-y-2">
            <p className="text-sm font-semibold">No vehicle logs found for this filter.</p>
            <p className="text-xs text-slate-400">Click "Log Vehicle Entry" or "Simulate Camera ANPR" to record an entry.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/70 text-slate-600 font-bold uppercase tracking-wider text-[10px]">
                  <th className="py-3 px-4">License Plate</th>
                  <th className="py-3 px-4">Access Status</th>
                  <th className="py-3 px-4">Owner / Resident Unit</th>
                  <th className="py-3 px-4">Entry Time</th>
                  <th className="py-3 px-4">Duration Inside</th>
                  <th className="py-3 px-4">Source</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {filteredLogs.map((log) => {
                  const isOverstay = log.is_inside && log.is_flagged_overstay;
                  const isResident = log.is_registered;

                  return (
                    <tr key={log.id} className="hover:bg-slate-50/80 transition-colors">
                      {/* Plate Badge */}
                      <td className="py-3 px-4">
                        <div className="inline-flex items-center px-2.5 py-1 rounded bg-slate-900 text-white font-mono font-bold text-xs tracking-wider shadow-xs border border-slate-700">
                          {log.vehicle_plate}
                        </div>
                      </td>

                      {/* Status Tag */}
                      <td className="py-3 px-4">
                        {isOverstay ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold text-[10px]">
                            <AlertTriangle className="w-3 h-3 text-rose-600" /> OVERSTAY RISK
                          </span>
                        ) : isResident ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold text-[10px]">
                            <ShieldCheck className="w-3 h-3 text-emerald-600" /> RESIDENT
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-bold text-[10px]">
                            VISITOR
                          </span>
                        )}
                      </td>

                      {/* Resident Info */}
                      <td className="py-3 px-4">
                        {log.resident_unit ? (
                          <div>
                            <span className="font-bold text-slate-800 block">{log.resident_unit}</span>
                            <span className="text-slate-500 text-[11px]">{log.resident_name || 'Registered Resident'}</span>
                          </div>
                        ) : (
                          <span className="text-slate-400 italic">Unassigned Visitor</span>
                        )}
                      </td>

                      {/* Entry Time */}
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                        {log.entry_time ? String(log.entry_time).slice(0, 16).replace('T', ' ') : 'N/A'}
                      </td>

                      {/* Duration Inside */}
                      <td className="py-3 px-4">
                        {log.is_inside ? (
                          <span className={`font-mono text-[11px] font-semibold flex items-center gap-1 ${
                            isOverstay ? 'text-rose-600 font-bold' : 'text-blue-600'
                          }`}>
                            <Clock className="w-3 h-3" /> {formatDuration(log)}
                          </span>
                        ) : (
                          <span className="text-slate-400 font-mono text-[11px]">Exited</span>
                        )}
                      </td>

                      {/* Ingestion Source */}
                      <td className="py-3 px-4">
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                          log.source === 'camera'
                            ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
                            : log.source === 'excel_import'
                            ? 'bg-slate-100 text-slate-700 border-slate-200'
                            : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                        }`}>
                          {log.source === 'camera' ? '📷 Camera ANPR' : log.source === 'excel_import' ? '📊 Excel Import' : '✍️ Manual'}
                        </span>
                      </td>

                      {/* Actions */}
                      <td className="py-3 px-4 text-right">
                        {log.is_inside ? (
                          <button
                            onClick={() => handleMarkExit(log.id, log.vehicle_plate)}
                            className="px-2.5 py-1 bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-[11px] rounded transition-colors inline-flex items-center gap-1 shadow-xs"
                            title="Record vehicle departure from society"
                          >
                            <LogOut className="w-3 h-3" /> Mark Exited
                          </button>
                        ) : (
                          <span className="text-slate-400 text-[11px] italic">Completed</span>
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

      {/* Visitor Passes Table */}
      {selectedTab === 'passes' && (
        <div className="bg-white rounded-lg border border-surface-border shadow-sm overflow-hidden">
          <div className="p-4 border-b border-surface-border bg-slate-50/50 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Shield className="w-4 h-4 text-brand-500" />
              <h2 className="font-bold text-navy text-sm">Visitor Passes ({passes.length})</h2>
            </div>
            <button
              onClick={() => { resetPassForm(); setShowCreatePassModal(true); }}
              className="px-3 py-1.5 bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors flex items-center gap-1.5"
            >
              <Plus className="w-3.5 h-3.5" /> Issue Pass
            </button>
          </div>

          {passesLoading ? (
            <div className="p-12 text-center text-slate-400 text-sm">Loading visitor passes...</div>
          ) : passes.length === 0 ? (
            <div className="p-12 text-center text-slate-500 space-y-2">
              <p className="text-sm font-semibold">No visitor passes found.</p>
              <p className="text-xs text-slate-400">Click "Issue Pass" to create a new gate pass for a guest.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-slate-600 font-bold uppercase tracking-wider text-[10px]">
                    <th className="py-3 px-4">Pass Code</th>
                    <th className="py-3 px-4">Visitor</th>
                    <th className="py-3 px-4">CNIC</th>
                    <th className="py-3 px-4">Vehicle</th>
                    <th className="py-3 px-4">Host Resident / Unit</th>
                    <th className="py-3 px-4">Validity</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-slate-700">
                  {passes.map((pass) => {
                    const status = getPassStatusBadge(pass);
                    const StatusIcon = status.icon;
                    return (
                      <tr key={pass.id} className="hover:bg-slate-50/80 transition-colors">
                        <td className="py-3 px-4">
                          <code className="font-mono text-sm bg-slate-100 px-2 py-1 rounded">{pass.pass_code}</code>
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-2">
                            <User className="w-4 h-4 text-slate-400" />
                            <span className="font-medium text-slate-900">{pass.visitor_name}</span>
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <span className="font-mono text-xs text-slate-600">{pass.visitor_cnic}</span>
                        </td>
                        <td className="py-3 px-4">
                          {pass.vehicle_plate ? (
                            <div className="flex items-center gap-2">
                              <Car className="w-4 h-4 text-slate-400" />
                              <span className="font-mono text-sm text-slate-700">{pass.vehicle_plate}</span>
                            </div>
                          ) : (
                            <span className="text-slate-400 text-sm">Walk-in</span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <div>
                            <p className="text-sm font-medium text-slate-900">{pass.resident_name || 'Unknown'}</p>
                            <p className="text-xs text-slate-500">{pass.resident_unit || ''}</p>
                          </div>
                        </td>
                        <td className="py-3 px-4 text-sm text-slate-600">
                          <div className="space-y-1">
                            <div className="flex items-center gap-1.5">
                              <Calendar className="w-3.5 h-3.5 text-slate-400" />
                              <span>From: {formatDateTime(pass.valid_from)}</span>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <Clock className="w-3.5 h-3.5 text-slate-400" />
                              <span>Until: {formatDateTime(pass.valid_until)}</span>
                            </div>
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <span className={`inline-flex items-center px-2.5 py-1 rounded border text-xs font-semibold ${status.class}`}>
                            {StatusIcon && <StatusIcon className="w-3 h-3 mr-1" />}
                            {status.label}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right">
                          <div className="flex items-center justify-end gap-2">
                            {status.label === 'Active' && (
                              <button
                                onClick={() => setVerifyResult({ status: 'valid', message: `✅ Pass ${pass.pass_code} is currently valid`, pass_details: pass })}
                                className="p-1.5 text-emerald-600 hover:bg-emerald-50 rounded-lg transition-colors"
                                title="This pass is active"
                              >
                                <CheckCircle2 className="w-4 h-4" />
                              </button>
                            )}
                            <button
                              onClick={() => handleDeletePass(pass.id)}
                              className="p-1.5 text-red-500 hover:bg-red-50 rounded-lg transition-colors"
                              title="Cancel pass"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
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

      {/* MODAL 1: MANUAL VEHICLE ENTRY LOG */}
      {showManualModal && (
        <div className="fixed inset-0 bg-navy/40 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-surface-border">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <Car className="w-5 h-5 text-brand-500" />
                <h3 className="font-bold text-navy text-base">Log Vehicle Gate Entry</h3>
              </div>
              <button
                onClick={() => setShowManualModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleManualSubmit} className="space-y-4 pt-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">License Plate Number *</label>
                <input
                  type="text"
                  required
                  placeholder="e.g. KHI-8921 or LEB-4412"
                  value={manualPlate}
                  onChange={(e) => setManualPlate(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono font-bold text-slate-800 uppercase focus:outline-none focus:border-brand-500 focus:bg-white"
                />
                <p className="text-[11px] text-slate-400 mt-1">
                  The system will automatically cross-check with the resident vehicle registry.
                </p>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowManualModal(false)}
                  className="px-4 py-2 bg-slate-100 text-slate-600 text-xs font-semibold rounded-lg hover:bg-slate-200 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors disabled:opacity-50"
                >
                  {submitting ? 'Recording...' : 'Record Entrance'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 2: CAMERA ANPR SIMULATOR */}
      {showCameraSimModal && (
        <div className="fixed inset-0 bg-navy/40 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-surface-border space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <Camera className="w-5 h-5 text-indigo-600" />
                <div>
                  <h3 className="font-bold text-navy text-base">Simulate ANPR Camera Trigger</h3>
                  <p className="text-xs text-slate-500">Test automatic license plate recognition webhook</p>
                </div>
              </div>
              <button
                onClick={() => setShowCameraSimModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCameraSimulate} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Camera Optical Sensor Location</label>
                <select
                  value={cameraId}
                  onChange={(e) => setCameraId(e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs text-slate-800 focus:outline-none focus:border-indigo-500 focus:bg-white"
                >
                  <option value="Gate-1-Entrance">Gate 1 - Main Entrance (ANPR Optical)</option>
                  <option value="Gate-2-Basement">Gate 2 - Basement Resident Ramp</option>
                  <option value="Service-Gate-North">Service Gate - Utility & Delivery</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Detected License Plate *</label>
                <div className="space-y-2">
                  <input
                    type="text"
                    required
                    value={cameraPlate}
                    onChange={(e) => setCameraPlate(e.target.value)}
                    className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono font-bold text-slate-800 uppercase focus:outline-none focus:border-indigo-500 focus:bg-white"
                  />
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-[10px] text-slate-400">Quick Test Samples:</span>
                    <button
                      type="button"
                      onClick={() => setCameraPlate('KHI-1234')}
                      className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 text-[10px] font-mono font-bold hover:bg-emerald-100"
                    >
                      KHI-1234 (Resident)
                    </button>
                    <button
                      type="button"
                      onClick={() => setCameraPlate('KHI-5678')}
                      className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 text-[10px] font-mono font-bold hover:bg-emerald-100"
                    >
                      KHI-5678 (Resident)
                    </button>
                    <button
                      type="button"
                      onClick={() => setCameraPlate('LEB-9988')}
                      className="px-2 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-mono font-bold hover:bg-amber-100"
                    >
                      LEB-9988 (Visitor)
                    </button>
                  </div>
                </div>
              </div>

              <div className="p-3 bg-indigo-50/70 border border-indigo-200 rounded-lg text-[11px] text-indigo-900 space-y-1">
                <p className="font-bold flex items-center gap-1">
                  <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
                  Hardware-ready Webhook
                </p>
                <p>
                  Hitting trigger dispatches to <code className="font-mono bg-white px-1 rounded">/api/v1/vehicles/camera-event</code> exactly as ANPR camera software will in production.
                </p>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowCameraSimModal(false)}
                  className="px-4 py-2 bg-slate-100 text-slate-600 text-xs font-semibold rounded-lg hover:bg-slate-200 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 bg-indigo-600 text-white text-xs font-semibold rounded-lg hover:bg-indigo-700 transition-colors disabled:opacity-50"
                >
                  {submitting ? 'Triggering...' : 'Trigger Camera Detection'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 3: EXCEL / CSV BULK IMPORT */}
      {showImportModal && (
        <div className="fixed inset-0 bg-navy/40 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-surface-border">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <FileSpreadsheet className="w-5 h-5 text-brand-500" />
                <h3 className="font-bold text-navy text-base">Bulk Import Vehicle Logs</h3>
              </div>
              <button
                onClick={() => setShowImportModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleBulkImport} className="space-y-4 pt-4">
              <div className="border-2 border-dashed border-slate-200 rounded-lg p-6 text-center space-y-2 hover:border-brand-500 transition-colors">
                <UploadCloud className="w-8 h-8 text-slate-400 mx-auto" />
                <div className="text-xs text-slate-600">
                  <label className="font-bold text-brand-600 hover:underline cursor-pointer">
                    Click to select CSV or Excel file
                    <input
                      type="file"
                      accept=".csv, .xlsx, .xls"
                      onChange={(e) => setImportFile(e.target.files[0])}
                      className="hidden"
                    />
                  </label>
                  <p className="text-[11px] text-slate-400 mt-1">Accepts gate registers or ANPR batch exports</p>
                </div>
                {importFile && (
                  <p className="text-xs font-bold text-navy font-mono">{importFile.name}</p>
                )}
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowImportModal(false)}
                  className="px-4 py-2 bg-slate-100 text-slate-600 text-xs font-semibold rounded-lg hover:bg-slate-200 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!importFile || submitting}
                  className="px-4 py-2 bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors disabled:opacity-50"
                >
                  {submitting ? 'Importing...' : 'Upload & Ingest Logs'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 4: CREATE VISITOR PASS */}
      {showCreatePassModal && (
        <div className="fixed inset-0 bg-navy/40 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-surface-border">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <Shield className="w-5 h-5 text-brand-500" />
                <h3 className="font-bold text-navy text-base">Issue Visitor Gate Pass</h3>
              </div>
              <button
                onClick={() => { setShowCreatePassModal(false); resetPassForm(); }}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreatePass} className="space-y-4 pt-4">
              {passFormError && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-red-700 text-sm">
                  {passFormError}
                </div>
              )}
              
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Host Resident *</label>
                <select
                  value={passFormData.resident_id}
                  onChange={(e) => setPassFormData({ ...passFormData, resident_id: e.target.value })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs text-slate-800 focus:outline-none focus:border-brand-500 focus:bg-white"
                  required
                >
                  <option value="">Select resident...</option>
                  {residents.map(r => (
                    <option key={r.id} value={r.id}>
                      {r.name} ({r.building} - Unit {r.unit_number})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Visitor Full Name *</label>
                <input
                  type="text"
                  value={passFormData.visitor_name}
                  onChange={(e) => setPassFormData({ ...passFormData, visitor_name: e.target.value })}
                  placeholder="Guest full name"
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs text-slate-800 focus:outline-none focus:border-brand-500 focus:bg-white"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Visitor CNIC *</label>
                <input
                  type="text"
                  value={passFormData.visitor_cnic}
                  onChange={(e) => setPassFormData({ ...passFormData, visitor_cnic: e.target.value })}
                  placeholder="e.g., 42101-1234567-1"
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs text-slate-800 focus:outline-none focus:border-brand-500 focus:bg-white"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Vehicle Plate (Optional)</label>
                <input
                  type="text"
                  value={passFormData.vehicle_plate}
                  onChange={(e) => setPassFormData({ ...passFormData, vehicle_plate: e.target.value.toUpperCase() })}
                  placeholder="e.g., ABC-123"
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono font-bold text-slate-800 uppercase focus:outline-none focus:border-brand-500 focus:bg-white"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Validity (Hours)</label>
                <select
                  value={passFormData.validity_hours}
                  onChange={(e) => setPassFormData({ ...passFormData, validity_hours: parseInt(e.target.value) })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs text-slate-800 focus:outline-none focus:border-brand-500 focus:bg-white"
                >
                  <option value={1}>1 Hour</option>
                  <option value={2}>2 Hours</option>
                  <option value={4}>4 Hours</option>
                  <option value={6}>6 Hours</option>
                  <option value={8}>8 Hours</option>
                  <option value={12}>12 Hours</option>
                  <option value={24}>24 Hours</option>
                </select>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => { setShowCreatePassModal(false); resetPassForm(); }}
                  className="px-4 py-2 bg-slate-100 text-slate-600 text-xs font-semibold rounded-lg hover:bg-slate-200 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={passSubmitting}
                  className="px-4 py-2 bg-brand-500 hover:bg-brand-600 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors disabled:opacity-50"
                >
                  {passSubmitting ? 'Creating...' : 'Issue Pass'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 5: VERIFY PASS CODE */}
      {showVerifyPassModal && (
        <div className="fixed inset-0 bg-navy/40 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-2xl border border-surface-border">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <Shield className="w-5 h-5 text-indigo-600" />
                <div>
                  <h3 className="font-bold text-navy text-base">Verify Pass Code</h3>
                  <p className="text-xs text-slate-500">Gate keeper verification</p>
                </div>
              </div>
              <button
                onClick={() => { setShowVerifyPassModal(false); setVerifyCode(''); setVerifyResult(null); }}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-lg"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-4 pt-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Pass Code</label>
                <input
                  type="text"
                  value={verifyCode}
                  onChange={(e) => setVerifyCode(e.target.value.toUpperCase())}
                  placeholder="e.g., LV-4821"
                  className="w-full bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 text-xs font-mono text-slate-800 focus:outline-none focus:border-indigo-500 focus:bg-white"
                  onKeyDown={(e) => e.key === 'Enter' && handleVerifyPass()}
                  autoFocus
                />
              </div>
              <button
                onClick={handleVerifyPass}
                disabled={verifying || !verifyCode.trim()}
                className="w-full py-2.5 bg-indigo-600 text-white text-xs font-semibold rounded-lg hover:bg-indigo-700 transition-colors disabled:opacity-50"
              >
                {verifying ? (
                  <span className="flex items-center justify-center gap-2">
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Verifying...
                  </span>
                ) : (
                  'Verify Pass'
                )}
              </button>

              {verifyResult && (
                <div className={`p-4 rounded-lg border ${
                  verifyResult.valid 
                    ? 'bg-emerald-50 border-emerald-200 text-emerald-800' 
                    : verifyResult.status === 'expired'
                      ? 'bg-amber-50 border-amber-200 text-amber-800'
                      : 'bg-red-50 border-red-200 text-red-800'
                }`}>
                  <div className="flex items-start gap-3">
                    {verifyResult.valid ? (
                      <CheckCircle2 className="w-5 h-5 text-emerald-600 mt-0.5 flex-shrink-0" />
                    ) : verifyResult.status === 'expired' ? (
                      <AlertTriangle className="w-5 h-5 text-amber-600 mt-0.5 flex-shrink-0" />
                    ) : (
                      <ShieldAlert className="w-5 h-5 text-red-600 mt-0.5 flex-shrink-0" />
                    )}
                    <div className="flex-1">
                      <p className="font-medium">{verifyResult.message}</p>
                      {verifyResult.pass_details && (
                        <div className="mt-3 space-y-1 text-sm">
                          <p><strong>Visitor:</strong> {verifyResult.pass_details.visitor_name}</p>
                          {verifyResult.pass_details.visitor_cnic && <p><strong>CNIC:</strong> {verifyResult.pass_details.visitor_cnic}</p>}
                          {verifyResult.pass_details.vehicle_plate && <p><strong>Vehicle:</strong> {verifyResult.pass_details.vehicle_plate}</p>}
                          {verifyResult.pass_details.resident_name && <p><strong>Host:</strong> {verifyResult.pass_details.resident_name} ({verifyResult.pass_details.resident_unit})</p>}
                          <p><strong>Valid:</strong> {formatDateTime(verifyResult.pass_details.valid_from)} to {formatDateTime(verifyResult.pass_details.valid_until)}</p>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
