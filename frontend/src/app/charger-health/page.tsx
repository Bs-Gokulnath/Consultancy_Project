'use client';

import React, { useState, useMemo, useEffect, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import Image from 'next/image';
import JSZip from 'jszip';
import { generateChargerHealthPDF } from '@/utils/pdfGenerator';
import { exportConnectorsToCSV } from '@/utils/excelExporter';
import DashboardView from '@/components/DashboardView';
import MultiSelectDropdown from '@/components/MultiSelectDropdown';

const API_URL = process.env.NEXT_PUBLIC_API_URL;

// ─── Helpers ─────────────────────────────────────────────────────────────────

const getConnectorType = (data: any) => {
  try {
    if (data?.info) {
      let info = data.info;
      if (typeof info === 'string') info = JSON.parse(info);
      if (Array.isArray(info) && info.length > 0) {
        const cs = info[0]['Connector Standard(AC/DC)'] || info[0]['Connector Standard'] || info[0]['ConnectorStandard'] || info[0]['Type'] || null;
        if (cs) return String(cs).toUpperCase().trim();
      }
    }
  } catch {}
  return null;
};

const aggregateResults = (resultsList: any[]) => {
  if (!resultsList?.length) return {};
  if (resultsList.length === 1) return resultsList[0] || {};
  const aggregated: any = {};
  const firstValidInfo = resultsList.find((r) => r?.info)?.info;
  resultsList.forEach((result) => {
    if (!result || typeof result !== 'object') return;
    Object.keys(result).forEach((key) => {
      if (key.startsWith('report_')) {
        if (!aggregated[key]) aggregated[key] = {};
        if (!result[key] || typeof result[key] !== 'object') return;
        Object.entries(result[key]).forEach(([metric, value]: any) => {
          if (typeof value === 'number') {
            aggregated[key][metric] = (aggregated[key][metric] || 0) + value;
          } else if (value && typeof value === 'object') {
            if (!aggregated[key][metric]) aggregated[key][metric] = {};
            Object.entries(value).forEach(([sk, sv]: any) => {
              if (typeof sv === 'number') aggregated[key][metric][sk] = (aggregated[key][metric][sk] || 0) + sv;
              else if (sv) aggregated[key][metric][sk] = sv;
            });
          } else {
            aggregated[key][metric] = value;
          }
        });
      } else if (Array.isArray(result[key])) {
        if (!aggregated[key]) aggregated[key] = [];
        aggregated[key] = [...aggregated[key], ...result[key]];
      } else if (key === 'info' || key === 'date') {
        if (!aggregated[key]) aggregated[key] = result[key];
      }
    });
  });
  if (firstValidInfo && !aggregated.info) aggregated.info = firstValidInfo;
  return aggregated;
};

const filterResultsByConnectorType = (results: any, connectorType: string) => {
  if (!results || connectorType === 'Combined') return results;
  const filtered: any = {};
  Object.entries(results).forEach(([key, data]) => {
    if (key === 'All Files') return;
    const ct = getConnectorType(data);
    if (ct === connectorType) filtered[key] = data;
  });
  if (Object.keys(filtered).length > 0) filtered['All Files'] = aggregateResults(Object.values(filtered));
  return filtered;
};

const getCPID = (data: any) => {
  try {
    if (!data?.info) return null;
    let info = data.info;
    if (typeof info === 'string') info = JSON.parse(info);
    if (Array.isArray(info) && info.length > 0)
      return info[0]['Charge Point id'] || info[0]['Charge Point Id'] || info[0]['chargePointId'] || null;
  } catch {}
  return null;
};

const getStationName = (data: any) => {
  try {
    if (!data?.info) return null;
    let info = data.info;
    if (typeof info === 'string') info = JSON.parse(info);
    if (Array.isArray(info) && info.length > 0)
      return info[0]['Station Alias Name'] || info[0]['Station Name'] || info[0]['stationName'] || info[0]['Station'] || null;
  } catch {}
  return null;
};

const getDisplayLabel = (data: any, fileName: string) => {
  const cpId = getCPID(data);
  const station = getStationName(data);
  if (station && cpId) return `${station} - ${cpId}`;
  if (cpId) return cpId;
  if (station) return station;
  return fileName;
};

// ─── Page ─────────────────────────────────────────────────────────────────────

interface User { id: string; email: string; role?: string; }

export default function ChargerHealthPage() {
  const router = useRouter();

  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    const token = localStorage.getItem('token');
    const userStr = localStorage.getItem('user');
    if (!token || !userStr) { router.push('/login'); return; }
    setUser(JSON.parse(userStr));
  }, [router]);

  const handleLogout = useCallback(() => {
    ['token', 'user', 'loginDate'].forEach(k => localStorage.removeItem(k));
    router.push('/login');
  }, [router]);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [totalFiles, setTotalFiles] = useState(0);
  const [processedFiles, setProcessedFiles] = useState(0);
  const [currentFileName, setCurrentFileName] = useState('');
  const [selectedMode, setSelectedMode] = useState('CMS');
  const [updatingCPReport, setUpdatingCPReport] = useState(false);
  const [cpReportMessage, setCpReportMessage] = useState<{ type: string; text: string } | null>(null);
  const [connectorType, setConnectorType] = useState('DC');
  const [showDashboard, setShowDashboard] = useState(false);

  const [allResults, setAllResults] = useState<any>(() => {
    try { const s = localStorage.getItem('zeon_allResults'); return s ? JSON.parse(s) : null; } catch { return null; }
  });
  const [selectedFiles, setSelectedFiles] = useState<string[]>(() => {
    try { const s = localStorage.getItem('zeon_selectedFiles'); const p = s ? JSON.parse(s) : ['All Files']; return Array.isArray(p) ? p : ['All Files']; } catch { return ['All Files']; }
  });
  const [failedFiles, setFailedFiles] = useState<any[]>(() => {
    try { const s = localStorage.getItem('zeon_failedFiles'); return s ? JSON.parse(s) : []; } catch { return []; }
  });

  useEffect(() => {
    if (allResults) { try { localStorage.setItem('zeon_allResults', JSON.stringify(allResults)); } catch {} }
    else localStorage.removeItem('zeon_allResults');
  }, [allResults]);
  useEffect(() => { localStorage.setItem('zeon_selectedFiles', JSON.stringify(selectedFiles)); }, [selectedFiles]);
  useEffect(() => { localStorage.setItem('zeon_failedFiles', JSON.stringify(failedFiles)); }, [failedFiles]);
  useEffect(() => {
    if (allResults) setSelectedFiles(['All Files']);
  }, [connectorType]);

  const result = useMemo(() => {
    if (!allResults) return null;
    const filtered = filterResultsByConnectorType(allResults, connectorType);
    if (selectedFiles.includes('All Files') || selectedFiles.length === 0) return filtered['All Files'] || filtered;
    if (selectedFiles.length === 1) return filtered[selectedFiles[0]];
    return aggregateResults(selectedFiles.map((f) => filtered[f]).filter(Boolean));
  }, [allResults, selectedFiles, connectorType]);

  const processFileAPI = async (file: File, mode: string) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('data_source', mode.toLowerCase());
    const res = await fetch(`${API_URL}/api/cp/process-file`, { method: 'POST', body: formData });
    if (!res.ok) throw new Error(`Server error: ${res.status}`);
    return res.json();
  };

  const handleUpload = async (file: File) => {
    if (!file) return;
    setUploading(true);
    setAllResults(null);
    setSelectedFiles(['All Files']);
    setUploadProgress(0);
    setProcessedFiles(0);
    setTotalFiles(0);
    setCurrentFileName('');

    try {
      const newResults: any = {};
      const newFailed: any[] = [];

      if (file.name.toLowerCase().endsWith('.zip') || file.type.includes('zip')) {
        const zip = await (JSZip as any).loadAsync(file);
        const toProcess: any[] = [];
        zip.forEach((path: string, entry: any) => {
          const name = entry.name.split('/').pop();
          const lower = entry.name.toLowerCase();
          if (!entry.dir && !entry.name.includes('__MACOSX') && !name.startsWith('.') && (lower.endsWith('.csv') || lower.endsWith('.xlsx') || lower.endsWith('.xls')))
            toProcess.push({ fileName: name, zipEntry: entry });
        });
        setTotalFiles(toProcess.length);
        let done = 0;
        const BATCH = 9;
        for (let i = 0; i < toProcess.length; i += BATCH) {
          const batch = toProcess.slice(i, i + BATCH);
          setCurrentFileName(`Batch ${Math.floor(i / BATCH) + 1}/${Math.ceil(toProcess.length / BATCH)}: Processing ${batch.length} files...`);
          const results = await Promise.all(batch.map(async ({ fileName, zipEntry }) => {
            try {
              const blob = await zipEntry.async('blob');
              const f = new File([blob], fileName, { type: 'application/octet-stream' });
              const data = await processFileAPI(f, selectedMode);
              return { fileName, data, success: true };
            } catch (e: any) {
              return { fileName, error: e.message, success: false };
            }
          }));
          results.forEach((r) => {
            if (r.success) newResults[r.fileName] = r.data;
            else newFailed.push({ name: r.fileName, reason: r.error });
            done++;
          });
          setProcessedFiles(done);
          setUploadProgress(Math.round((done / toProcess.length) * 100));
        }
      } else {
        setTotalFiles(1);
        setCurrentFileName(file.name);
        try {
          const data = await processFileAPI(file, selectedMode);
          newResults[file.name] = data;
          setProcessedFiles(1);
          setUploadProgress(100);
        } catch (e: any) {
          newFailed.push({ name: file.name, reason: e.message });
          setProcessedFiles(1);
          setUploadProgress(100);
        }
      }

      setFailedFiles(newFailed);
      const keys = Object.keys(newResults);
      if (keys.length === 0) throw new Error('No valid files processed.');
      newResults['All Files'] = aggregateResults(Object.values(newResults));
      setAllResults(newResults);
    } catch (err: any) {
      alert(`Error: ${err.message}`);
      setAllResults(null);
      setSelectedFile(null);
    } finally {
      setUploading(false);
    }
  };

  const handleUpdateCPReport = async () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.xlsx,.xls,.csv';
    input.onchange = async (e: any) => {
      const file = e.target.files[0];
      if (!file) return;
      setUpdatingCPReport(true);
      setCpReportMessage(null);
      try {
        const form = new FormData();
        form.append('file', file);
        const res = await fetch(`${API_URL}/api/cp/update-cp-report`, { method: 'POST', body: form });
        const data = await res.json();
        if (res.ok) setCpReportMessage({ type: 'success', text: `CP Report updated! ${data.statistics?.total_records ?? ''} records loaded.` });
        else setCpReportMessage({ type: 'error', text: data.detail || 'Failed to update CP report' });
      } catch {
        setCpReportMessage({ type: 'error', text: 'Network error: Failed to connect to server' });
      } finally {
        setUpdatingCPReport(false);
        setTimeout(() => setCpReportMessage(null), 5000);
      }
    };
    input.click();
  };

  // ─── Render ───────────────────────────────────────────────────────────────

  return (
    <div className="h-screen overflow-hidden flex flex-col">
      {/* ── Top Navigation Bar ── */}
      <nav className="bg-white border-b border-gray-200 shadow-sm sticky top-0 z-40 flex-shrink-0">
        <div className="px-6 py-3 flex justify-between items-center">
          <div className="flex items-center gap-3">
            <Image src="/logo_red.jpeg" alt="Zeon Logo" width={36} height={36} className="object-contain rounded-lg shadow-sm" priority />
            <div>
              <h1 className="text-lg font-bold text-gray-900 tracking-tight">Charger Health Report</h1>
              <p className="text-xs text-gray-500">Upload & Analyze Charger Data</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button onClick={() => router.push('/dashboard')}
              className="px-4 py-2 text-sm font-semibold bg-gray-700 hover:bg-gray-800 text-white rounded-lg transition-all shadow-md hover:shadow-lg duration-300 flex items-center gap-2">
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" />
              </svg>
              Dashboard
            </button>
            <button onClick={() => router.push('/get-logs')}
              className="px-4 py-2 text-sm font-semibold bg-gray-700 hover:bg-gray-800 text-white rounded-lg transition-all shadow-md hover:shadow-lg duration-300 flex items-center gap-2">
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
              </svg>
              Get Logs
            </button>
            {user?.role === 'admin' && (
              <button onClick={() => router.push('/admin-panel')}
                className="px-4 py-2 text-sm font-semibold bg-red-600 hover:bg-red-700 text-white rounded-lg transition-all shadow-md hover:shadow-lg duration-300 flex items-center gap-2">
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" /><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                </svg>
                Admin Panel
              </button>
            )}
            <button onClick={handleLogout}
              className="px-5 py-2 text-sm font-semibold bg-gray-100 text-gray-700 hover:bg-gray-200 border border-gray-300 rounded-lg transition-all shadow-sm hover:shadow-md duration-300">
              Logout
            </button>
            {user?.email && (
              <span className="text-sm font-medium text-gray-600 bg-gray-100 px-4 py-2 rounded-lg border border-gray-200">{user.email}</span>
            )}
          </div>
        </div>
      </nav>

      <div className={`bg-white w-full flex-1 overflow-hidden flex flex-col ${result ? 'p-0' : 'flex items-center justify-center p-4'}`}>

        {/* ── Upload Screen ── */}
        {!result && (
          <div className="max-w-xl w-full bg-white rounded-2xl p-8 shadow-[0_0_50px_rgba(0,0,0,0.1)] border-2 border-black relative mx-auto">
            <div className="flex justify-center mb-4">
              <Image src="/logo_red.jpeg" alt="Zeon" width={80} height={48} className="h-12 w-auto" />
            </div>
            <h1 className="text-3xl font-bold text-black mb-2 text-center">Charger Health Report</h1>
            <p className="text-sm text-gray-700 text-center mb-3">Upload your Excel, CSV, or ZIP file to generate the report</p>

            <div className="flex flex-col items-center gap-3 mb-4">
              <div className="flex items-center gap-3 flex-wrap justify-center">
                <span className={`text-xs font-semibold ${selectedMode === 'CMS' ? 'text-orange-600' : 'text-gray-400'}`}>CMS</span>
                <button
                  onClick={() => setSelectedMode((m) => (m === 'CMS' ? 'S3' : 'CMS'))}
                  className={`relative w-14 h-7 rounded-full transition-all duration-300 ${selectedMode === 'S3' ? 'bg-orange-500' : 'bg-gray-300'}`}
                >
                  <div className={`absolute top-1 left-1 w-5 h-5 bg-white rounded-full shadow-md transition-transform duration-300 ${selectedMode === 'S3' ? 'translate-x-7' : 'translate-x-0'}`} />
                </button>
                <span className={`text-xs font-semibold ${selectedMode === 'S3' ? 'text-orange-600' : 'text-gray-400'}`}>S3</span>

                <button onClick={handleUpdateCPReport} disabled={updatingCPReport}
                  className="ml-4 bg-blue-600 text-white text-xs font-semibold px-4 py-2 rounded-lg hover:bg-blue-700 transition-all shadow-md disabled:opacity-50 flex items-center gap-2">
                  {updatingCPReport ? (
                    <><svg className="animate-spin h-3 w-3" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"/></svg>Updating...</>
                  ) : 'Update CP Report'}
                </button>

                <button onClick={() => router.push('/get-logs')}
                  className="ml-2 bg-green-600 text-white text-xs font-semibold px-4 py-2 rounded-lg hover:bg-green-700 transition-all shadow-md flex items-center gap-2">
                  <svg xmlns="http://www.w3.org/2000/svg" className="h-3 w-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                  </svg>
                  Download Logs
                </button>
              </div>

              {cpReportMessage && (
                <div className={`text-xs font-medium px-3 py-1.5 rounded-lg ${cpReportMessage.type === 'success' ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}`}>
                  {cpReportMessage.text}
                </div>
              )}
            </div>

            <p className="text-xs text-center mb-4 text-orange-600 font-semibold">Data Source: {selectedMode}</p>

            <div
              className={`border-3 border-dashed rounded-2xl py-8 px-6 text-center transition-all duration-300 cursor-pointer relative ${isDragging ? 'border-red-600 bg-red-50 scale-105' : 'border-gray-400 bg-gray-50 hover:border-red-600 hover:bg-gray-100'}`}
              onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
              onDragLeave={(e) => { e.preventDefault(); setIsDragging(false); }}
              onDrop={(e) => { e.preventDefault(); setIsDragging(false); const f = e.dataTransfer.files[0]; if (f) { setSelectedFile(f); handleUpload(f); } }}
            >
              {!selectedFile ? (
                <>
                  <div className="text-red-600 mx-auto mb-3 flex justify-center">
                    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
                    </svg>
                  </div>
                  <h3 className="text-lg font-semibold text-gray-800 mb-2">Drag & Drop your file here</h3>
                  <p className="text-gray-400 text-xs my-3 font-medium">or</p>
                  <label htmlFor="file-input" className="inline-block bg-black text-white py-2 px-6 rounded-xl font-semibold cursor-pointer hover:bg-red-600 hover:shadow-[0_10px_25px_rgba(220,38,38,0.4)] text-sm">
                    Browse Files
                  </label>
                  <input id="file-input" type="file" accept=".csv,.xlsx,.xls,.zip" onChange={(e) => { const f = e.target.files?.[0]; if (f) { setSelectedFile(f); handleUpload(f); } }} className="hidden" />
                  <p className="text-gray-400 text-xs mt-3">Supported formats: CSV, XLSX, XLS, ZIP</p>
                </>
              ) : (
                <div className="flex items-center gap-3 p-4 bg-white rounded-xl border-2 border-gray-200">
                  <div className="text-red-600 flex-shrink-0">
                    <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><polyline points="13 2 13 9 20 9"/>
                    </svg>
                  </div>
                  <div className="flex-1 text-left">
                    <h3 className="text-sm font-semibold text-gray-800 break-all">{selectedFile.name}</h3>
                    <p className="text-xs text-gray-600">{(selectedFile.size / 1024).toFixed(2)} KB</p>
                  </div>
                  <button onClick={() => { setSelectedFile(null); setAllResults(null); }} disabled={uploading}
                    className="bg-red-100 rounded-lg w-8 h-8 flex items-center justify-center text-red-600 hover:bg-red-400 hover:text-white disabled:opacity-50">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ── Upload Progress ── */}
        {uploading && (
          <div className="max-w-xl w-full mx-auto mt-6 px-5">
            <div className="bg-white rounded-2xl shadow-[0_0_50px_rgba(0,0,0,0.1)] border-2 border-black overflow-hidden">
              <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
                <div className="flex items-center gap-2">
                  <svg className="animate-spin h-5 w-5 text-red-600" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"/></svg>
                  <span className="text-base font-bold text-black">PROCESSING DATA...</span>
                </div>
                <span className="text-2xl font-bold text-red-600">{uploadProgress}%</span>
              </div>
              <div className="px-6 py-4">
                <div className="w-full h-3 bg-gray-200 rounded-full overflow-hidden shadow-inner">
                  <div className="h-full bg-gradient-to-r from-red-500 to-red-600 transition-all duration-300" style={{ width: `${uploadProgress}%` }} />
                </div>
              </div>
              {totalFiles > 0 && (
                <div className="px-6 pb-4 space-y-2">
                  <p className="text-sm text-gray-700 font-medium">Processing <b>{processedFiles}</b> of <b>{totalFiles}</b> file{totalFiles > 1 ? 's' : ''}</p>
                  {currentFileName && (
                    <div className="bg-gray-50 rounded-lg px-3 py-2 border border-gray-200">
                      <p className="text-xs text-gray-500 mb-0.5">Current:</p>
                      <p className="text-xs text-gray-800 font-medium truncate">{currentFileName}</p>
                    </div>
                  )}
                  <p className="text-xs text-gray-400 italic">Processing on High-Performance Cluster...</p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ── Results Screen ── */}
        {result && (
          <div className="flex-1 overflow-auto flex flex-col h-full">
            {/* Sticky top bar */}
            <div className="flex items-center justify-between px-4 py-2 bg-white border-b border-gray-200 sticky top-0 z-20 flex-wrap gap-2">
              <Image src="/logo_red.jpeg" alt="Zeon" width={60} height={32} className="h-8 w-auto" />
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 bg-red-600 rounded-full flex items-center justify-center flex-shrink-0">
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="3"><polyline points="20 6 9 17 4 12"/></svg>
                </div>
                <h3 className="text-base font-bold text-black">Processing Completed!</h3>
              </div>

              {/* Connector Type Filter */}
              <div className="flex items-center bg-gray-100 rounded-lg p-0.5 border border-gray-200">
                {(['AC', 'Combined', 'DC'] as const).map((ct) => (
                  <button key={ct} onClick={() => setConnectorType(ct)}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-all duration-200 ${connectorType === ct ? (ct === 'AC' ? 'bg-blue-600 text-white shadow-sm' : ct === 'DC' ? 'bg-green-600 text-white shadow-sm' : 'bg-gray-700 text-white shadow-sm') : 'bg-transparent text-gray-600 hover:text-gray-800'}`}>
                    {ct}
                  </button>
                ))}
              </div>

              {/* File Filter */}
              {allResults && Object.keys(allResults).length > 1 && (
                <div className="flex items-center gap-2 flex-1">
                  <label className="text-gray-700 text-sm font-semibold whitespace-nowrap">Filter by CPID:</label>
                  <MultiSelectDropdown
                    options={[
                      { value: 'All Files', label: 'All Files (Aggregated)' },
                      ...Object.keys(allResults).filter((k) => {
                        if (k === 'All Files') return false;
                        const ct = getConnectorType(allResults[k]);
                        return connectorType === 'Combined' || ct === connectorType;
                      }).sort().map((k) => ({ value: k, label: getDisplayLabel(allResults[k], k) }))
                    ]}
                    selectedValues={selectedFiles}
                    onChange={setSelectedFiles}
                    placeholder="Search Station or CPID..."
                    allLabel="All Files (Aggregated)"
                  />
                  {!selectedFiles.includes('All Files') && selectedFiles.length > 0 && (
                    <button onClick={() => setSelectedFiles(['All Files'])} className="bg-gray-600 text-white text-xs font-semibold px-3 py-1 rounded-lg hover:bg-gray-700">Clear All Filters</button>
                  )}
                  <div className="bg-red-600 text-white text-xs font-bold px-2 py-1 rounded-full whitespace-nowrap">
                    {Object.keys(allResults).filter((k) => { if (k === 'All Files') return false; const ct = getConnectorType(allResults[k]); return connectorType === 'Combined' || ct === connectorType; }).length} Success
                  </div>
                  {failedFiles.length > 0 && (
                    <div className="bg-gray-600 text-white text-xs font-bold px-2 py-1 rounded-full whitespace-nowrap">{failedFiles.length} Failed</div>
                  )}
                </div>
              )}
              <div className="h-8 w-auto opacity-0"><div className="h-8 w-16" /></div>
            </div>

            {/* Data tables */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-2 p-2 flex-1 overflow-auto">
              {Object.entries(result)
                .filter(([key]) => !key.startsWith('report_') && key !== 'date' && key !== 'info')
                .map(([connectorKey, connectorData]) => {
                  if (!Array.isArray(connectorData) || connectorData.length === 0) return null;
                  const allKeys: Set<string> = new Set();
                  connectorData.forEach((item: any) => { if (typeof item === 'object') Object.keys(item).forEach((k) => allKeys.add(k)); });
                  let headers = Array.from(allKeys);
                  const excluded = ['IS_PREPARING'];
                  headers = headers.filter((h) => !excluded.includes(h.toUpperCase()));
                  const startKey = headers.find((h) => h.toUpperCase() === 'SESSION_START_TIME');
                  const endKey = headers.find((h) => h.toUpperCase() === 'SESSION_END_TIME');
                  const cpidKey = headers.find((h) => h.toUpperCase() === 'CP_ID');
                  const connKey = headers.find((h) => h.toUpperCase() === 'CONNECTOR_ID');
                  const ordered: string[] = [];
                  if (cpidKey) ordered.push(cpidKey);
                  if (connKey) ordered.push(connKey);
                  ordered.push('__CHARGER_TYPE__');
                  if (startKey) ordered.push(startKey);
                  if (endKey) ordered.push(endKey);
                  const rest = headers.filter((h) => h !== startKey && h !== endKey && h !== cpidKey && h !== connKey);
                  const finalHeaders = [...ordered, ...rest];
                  const ct = getConnectorType(result) || 'Unknown';

                  return (
                    <div key={connectorKey} className="bg-white border border-gray-300 overflow-hidden flex flex-col">
                      <div className="overflow-x-auto overflow-y-auto max-h-[calc(100vh-200px)]">
                        <table className="w-full border-collapse">
                          <thead className="bg-black sticky top-0 z-10">
                            <tr>
                              <th className="px-2 py-1 text-left text-[10px] font-bold text-white uppercase border-r border-gray-700">#</th>
                              {finalHeaders.map((h) => {
                                let label = h.replace(/_/g, ' ');
                                if (h.toUpperCase() === 'CP_ID') label = 'CPID';
                                if (h.toUpperCase() === 'CONNECTOR_ID') label = 'Connector ID';
                                if (h === '__CHARGER_TYPE__') label = 'CHARGER TYPE';
                                return <th key={h} className="px-2 py-1 text-left text-[10px] font-bold text-white uppercase border-r border-gray-700 last:border-r-0">{label}</th>;
                              })}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-gray-200">
                            {(connectorData as any[]).map((record: any, idx: number) => (
                              <tr key={idx} className={`hover:bg-red-50 transition-colors ${idx % 2 === 0 ? 'bg-white' : 'bg-gray-50'}`}>
                                <td className="px-2 py-1 text-[10px] font-bold text-red-600 border-r border-gray-200">{idx + 1}</td>
                                {finalHeaders.map((h) => {
                                  if (h === '__CHARGER_TYPE__') return (
                                    <td key={h} className="px-2 py-1 text-[10px] border-r border-gray-200">
                                      <span className={`font-bold px-2 py-0.5 rounded text-white ${ct === 'AC' ? 'bg-blue-600' : ct === 'DC' ? 'bg-green-600' : 'bg-gray-600'}`}>{ct}</span>
                                    </td>
                                  );
                                  const val = record[h];
                                  return (
                                    <td key={h} className="px-2 py-1 text-[10px] text-gray-700 border-r border-gray-200 last:border-r-0">
                                      {val === null || val === undefined ? <span className="text-gray-400 italic">null</span>
                                        : typeof val === 'object' ? <pre className="text-[9px] bg-gray-100 p-1 rounded overflow-x-auto max-w-[100px]">{JSON.stringify(val, null, 2)}</pre>
                                        : typeof val === 'boolean' ? <span className={`px-1 py-0.5 rounded text-[9px] font-semibold ${val ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-800'}`}>{String(val)}</span>
                                        : typeof val === 'number' ? <span className="font-mono font-semibold text-black">{val}</span>
                                        : <span className="font-medium">{String(val)}</span>}
                                    </td>
                                  );
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  );
                })}
            </div>

            {/* Bottom action bar */}
            <div className="sticky bottom-0 flex gap-2 px-4 py-2 bg-gray-100 border-t-2 border-gray-300 z-10">
              <button onClick={() => {
                const filtered = filterResultsByConnectorType(allResults, connectorType);
                const isAll = selectedFiles.includes('All Files') || !selectedFiles.length;
                const data = isAll ? filtered['All Files'] || filtered : result;
                let fname = isAll ? 'Combined_Report' : (getCPID(result) || selectedFiles[0] || 'Report');
                if (connectorType !== 'Combined') fname += `_${connectorType}`;
                generateChargerHealthPDF(data, fname);
              }} className="flex-1 bg-red-600 text-white py-3 px-6 rounded-xl text-base font-semibold hover:bg-red-700 flex items-center justify-center gap-2 min-w-[180px]">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/><line x1="9" y1="15" x2="15" y2="15"/></svg>
                Download PDF Report
              </button>
              <button onClick={() => {
                const filtered = filterResultsByConnectorType(allResults, connectorType);
                const isAll = selectedFiles.includes('All Files') || !selectedFiles.length;
                const data = isAll ? filtered['All Files'] || result : result;
                let fname = isAll ? 'All_Files_Connectors' : (getCPID(result) ? `${getCPID(result)}_Connectors` : 'Connectors_Data');
                if (connectorType !== 'Combined') fname += `_${connectorType}`;
                exportConnectorsToCSV(data, fname);
              }} className="flex-1 bg-green-600 text-white py-3 px-6 rounded-xl text-base font-semibold hover:bg-green-700 flex items-center justify-center gap-2 min-w-[180px]">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
                Download CSV
              </button>
              <button onClick={() => setShowDashboard(true)} className="flex-1 bg-blue-600 text-white py-3 px-6 rounded-xl text-base font-semibold hover:bg-blue-700 flex items-center justify-center gap-2 min-w-[180px]">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M3 3v18h18"/><path d="M18.7 8l-5.1 5.2-2.8-2.7L7 14.3"/></svg>
                Analytics Dashboard
              </button>
              <button onClick={() => { setAllResults(null); setSelectedFile(null); }} className="flex-1 bg-white text-black border-2 border-black py-3 px-6 rounded-xl text-base font-semibold hover:bg-black hover:text-white flex items-center justify-center gap-2 min-w-[180px]">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>
                Process Another File
              </button>
            </div>
          </div>
        )}
      </div>

      {showDashboard && result && (
        <DashboardView result={result} onClose={() => setShowDashboard(false)} selectedFiles={selectedFiles} setSelectedFiles={setSelectedFiles} allResults={allResults} />
      )}
    </div>
  );
}
