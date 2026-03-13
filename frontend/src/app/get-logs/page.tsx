'use client';

import { useState, useEffect, useRef } from 'react';
import { Calendar, Download, X } from 'lucide-react';
import { useRouter } from 'next/navigation';
import Image from 'next/image';

const API_URL = process.env.NEXT_PUBLIC_API_URL;

type DateSpec = { year: string; month: string; day: string };

interface CpidInfo {
  cpid: string;
  displayName: string;
}

interface User { id: string; email: string; role?: string; }

const GetLogsPage = () => {
  const router = useRouter();

  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    const token = localStorage.getItem('token');
    const userStr = localStorage.getItem('user');
    if (!token || !userStr) { router.push('/login'); return; }
    setUser(JSON.parse(userStr));
  }, [router]);

  const handleLogout = () => {
    ['token', 'user', 'loginDate'].forEach(k => localStorage.removeItem(k));
    router.push('/login');
  };

  const [selectedDate, setSelectedDate] = useState<Date | null>(null);
  const [selectedEndDate, setSelectedEndDate] = useState<Date | null>(null);
  const [showCalendar, setShowCalendar] = useState(false);
  const [currentMonth, setCurrentMonth] = useState(new Date());
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const [cpid, setCpid] = useState('');
  const [stationName, setStationName] = useState('');
  const [stationSearchInput, setStationSearchInput] = useState('');
  const [showStationDropdown, setShowStationDropdown] = useState(false);
  const [stations, setStations] = useState<string[]>([]);
  const [loadingStations, setLoadingStations] = useState(false);
  const [stationCpids, setStationCpids] = useState<CpidInfo[]>([]);
  const [selectedStationCpids, setSelectedStationCpids] = useState<string[]>([]);
  const [loadingStationCpids, setLoadingStationCpids] = useState(false);
  const stationDropdownRef = useRef<HTMLDivElement>(null);

  const [oemName, setOemName] = useState('');
  const [oemSearchInput, setOemSearchInput] = useState('');
  const [showOemDropdown, setShowOemDropdown] = useState(false);
  const [oems, setOems] = useState<string[]>([]);
  const [loadingOems, setLoadingOems] = useState(false);
  const [oemCpids, setOemCpids] = useState<CpidInfo[]>([]);
  const [selectedOemCpids, setSelectedOemCpids] = useState<string[]>([]);
  const [loadingOemCpids, setLoadingOemCpids] = useState(false);
  const oemDropdownRef = useRef<HTMLDivElement>(null);

  const [isDragging, setIsDragging] = useState(false);
  const [dragStartDate, setDragStartDate] = useState<Date | null>(null);
  const [downloadFormat, setDownloadFormat] = useState<'separate' | 'merged'>('separate');

  const daysInMonth = (date: Date) => new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
  const firstDayOfMonth = (date: Date) => new Date(date.getFullYear(), date.getMonth(), 1).getDay();

  const formatDate = (date: Date | null) => {
    if (!date) return '';
    return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
  };

  const isSameDay = (d1: Date | null, d2: Date | null) => {
    if (!d1 || !d2) return false;
    return d1.getDate() === d2.getDate() && d1.getMonth() === d2.getMonth() && d1.getFullYear() === d2.getFullYear();
  };

  const isInRange = (d: Date, s: Date | null, e: Date | null) => {
    if (!s || !e || !d) return false;
    return d >= s && d <= e;
  };

  const handleQuickDateRange = (days: number) => {
    const end = new Date();
    const start = new Date();
    start.setDate(start.getDate() - days);
    setSelectedDate(start);
    setSelectedEndDate(end);
    setError('');
  };

  // Fetch stations
  useEffect(() => {
    setLoadingStations(true);
    fetch(`${API_URL}/api/logs/stations`)
      .then((r) => r.json())
      .then((d) => setStations(d.stations || []))
      .catch(() => {})
      .finally(() => setLoadingStations(false));
  }, []);

  // Fetch OEMs
  useEffect(() => {
    setLoadingOems(true);
    fetch(`${API_URL}/api/logs/oems`)
      .then((r) => r.json())
      .then((d) => setOems(d.oems || []))
      .catch(() => {})
      .finally(() => setLoadingOems(false));
  }, []);

  // Close dropdowns on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (stationDropdownRef.current && !stationDropdownRef.current.contains(e.target as Node))
        setShowStationDropdown(false);
      if (oemDropdownRef.current && !oemDropdownRef.current.contains(e.target as Node))
        setShowOemDropdown(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const filteredStations = stations.filter((s) =>
    stationSearchInput ? s.toLowerCase().includes(stationSearchInput.toLowerCase()) : true
  );

  const filteredOems = oems.filter((o) =>
    oemSearchInput ? o.toLowerCase().includes(oemSearchInput.toLowerCase()) : true
  );

  const handleStationSelect = async (station: string) => {
    setStationName(station);
    setStationSearchInput(station);
    setShowStationDropdown(false);
    if (station) {
      setCpid('');
      setSelectedStationCpids([]);
      setOemName('');
      setOemSearchInput('');
      setOemCpids([]);
      setSelectedOemCpids([]);
      setLoadingStationCpids(true);
      try {
        const r = await fetch(`${API_URL}/api/logs/stations/${encodeURIComponent(station)}/cpids`);
        if (r.ok) {
          const d = await r.json();
          setStationCpids(d.cpids || []);
        } else {
          setStationCpids([]);
        }
      } catch {
        setStationCpids([]);
      } finally {
        setLoadingStationCpids(false);
      }
    } else {
      setStationCpids([]);
      setSelectedStationCpids([]);
    }
  };

  const handleOemSelect = async (oem: string) => {
    setOemName(oem);
    setOemSearchInput(oem);
    setShowOemDropdown(false);
    if (oem) {
      setCpid('');
      setStationName('');
      setStationSearchInput('');
      setStationCpids([]);
      setSelectedStationCpids([]);
      setSelectedOemCpids([]);
      setLoadingOemCpids(true);
      try {
        const r = await fetch(`${API_URL}/api/logs/oems/${encodeURIComponent(oem)}/cpids`);
        if (r.ok) {
          const d = await r.json();
          setOemCpids(d.cpids || []);
        } else {
          setOemCpids([]);
        }
      } catch {
        setOemCpids([]);
      } finally {
        setLoadingOemCpids(false);
      }
    } else {
      setOemCpids([]);
      setSelectedOemCpids([]);
    }
  };

  const handleFetchData = async () => {
    if (!selectedDate) { setError('Please select a date'); return; }
    setIsLoading(true);
    setError('');

    const toSpec = (d: Date): DateSpec => ({
      year: String(d.getFullYear()),
      month: String(d.getMonth() + 1).padStart(2, '0'),
      day: String(d.getDate()).padStart(2, '0'),
    });

    const start = toSpec(selectedDate);
    const end = toSpec(selectedEndDate || selectedDate);
    const token = typeof window !== 'undefined' ? localStorage.getItem('token') : null;

    const activeCpids = selectedStationCpids.length > 0 ? selectedStationCpids
      : selectedOemCpids.length > 0 ? selectedOemCpids : null;

    const body = {
      startDate: start,
      endDate: end,
      cpid: cpid.trim() || null,
      cpids: activeCpids,
      stationName: (!activeCpids && !cpid.trim() && stationName && !oemName) ? stationName : null,
      oemName: (!activeCpids && !cpid.trim() && !stationName && oemName) ? oemName : null,
      downloadFormat,
    };

    try {
      const res = await fetch(`${API_URL}/api/logs/download`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token && { Authorization: `Bearer ${token}` }),
        },
        body: JSON.stringify(body),
      });

      if (!res.ok) {
        const errText = await res.text();
        throw new Error(`Failed to fetch logs: ${res.status} — ${errText}`);
      }

      const blob = await res.blob();
      if (blob.size === 0) throw new Error('No log files found for the selected date(s)');

      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
      const sm = months[parseInt(start.month) - 1];
      const em = months[parseInt(end.month) - 1];
      const prefix = stationName ? stationName.replace(/[^a-zA-Z0-9]/g, '_') : cpid || '';
      const isSingle = start.year === end.year && start.month === end.month && start.day === end.day;
      const filename = prefix
        ? (isSingle ? `${prefix}_${start.day}th_${sm}_${start.year}.zip` : `${prefix}_${start.day}th_${sm}_to_${end.day}th_${em}_${end.year}.zip`)
        : (isSingle ? `${start.day}th ${sm} ${start.year}.zip` : `${start.day}th ${sm} to ${end.day}th ${em} ${end.year}.zip`);
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { window.URL.revokeObjectURL(url); document.body.removeChild(a); }, 100);
      setShowCalendar(false);
    } catch (err: any) {
      setError(err.message || 'Failed to download logs');
    } finally {
      setIsLoading(false);
    }
  };

  const renderCalendarForMonth = (monthDate: Date) => {
    const days = daysInMonth(monthDate);
    const firstDay = firstDayOfMonth(monthDate);
    const weeks: React.ReactNode[] = [];
    let week: React.ReactNode[] = [];
    const today = new Date();

    for (let i = 0; i < firstDay; i++) week.push(<div key={`e${i}`} />);

    for (let day = 1; day <= days; day++) {
      const d = new Date(monthDate.getFullYear(), monthDate.getMonth(), day);
      const isSelected = isSameDay(d, selectedDate) || isSameDay(d, selectedEndDate);
      const inRange = isInRange(d, selectedDate, selectedEndDate) && !isSelected;
      const isToday = isSameDay(d, today);

      week.push(
        <button
          key={day}
          onMouseDown={() => {
            setIsDragging(true);
            setDragStartDate(d);
            setSelectedDate(d);
            setSelectedEndDate(null);
          }}
          onMouseEnter={() => {
            if (isDragging && dragStartDate) {
              if (d >= dragStartDate) { setSelectedDate(dragStartDate); setSelectedEndDate(d); }
              else { setSelectedDate(d); setSelectedEndDate(dragStartDate); }
            }
          }}
          onMouseUp={() => setIsDragging(false)}
          className={`
            relative p-3 text-center rounded-lg transition-all duration-150
            ${isToday && !isSelected && !inRange ? 'ring-2 ring-blue-400 font-bold' : ''}
            ${isSelected ? 'bg-gradient-to-br from-blue-500 to-blue-600 text-white shadow-lg scale-105 font-semibold' : ''}
            ${inRange ? 'bg-blue-100 text-blue-900 font-medium' : ''}
            ${!isSelected && !inRange ? 'hover:bg-gray-100 hover:scale-105' : ''}
            ${!isSelected && !inRange && !isToday ? 'text-gray-700' : ''}
            cursor-pointer select-none
          `}
        >{day}</button>
      );

      if (week.length === 7) {
        weeks.push(<div key={`w${weeks.length}`} className="grid grid-cols-7 gap-2">{week}</div>);
        week = [];
      }
    }
    if (week.length > 0) weeks.push(<div key={`w${weeks.length}`} className="grid grid-cols-7 gap-2">{week}</div>);
    return weeks;
  };

  const SpinnerSVG = () => (
    <svg className="animate-spin h-4 w-4 text-blue-600" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z" />
    </svg>
  );

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <nav className="bg-white border-b border-gray-200 shadow-sm sticky top-0 z-40">
        <div className="px-6 py-3 flex justify-between items-center">
          <div className="flex items-center gap-3">
            <Image src="/logo_red.jpeg" alt="Zeon Logo" width={36} height={36} className="object-contain rounded-lg shadow-sm" priority />
            <div>
              <h1 className="text-lg font-bold text-gray-900 tracking-tight">Get Logs</h1>
              <p className="text-xs text-gray-500">Download Server Logs</p>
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
            <button onClick={() => router.push('/charger-health')}
              className="px-4 py-2 text-sm font-semibold bg-orange-600 hover:bg-orange-700 text-white rounded-lg transition-all shadow-md hover:shadow-lg duration-300 flex items-center gap-2">
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />
              </svg>
              Charger Health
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

      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="bg-white rounded-lg shadow p-6">
          <h2 className="text-xl font-semibold text-gray-900 mb-6">Download Server Logs</h2>

          <div className="space-y-4">

            {/* Station Filter */}
            <div className="relative" ref={stationDropdownRef}>
              <label className="block text-sm font-medium text-gray-700 mb-2">
                Filter by Station Name (Optional)
              </label>
              <input
                type="text"
                value={stationSearchInput}
                onChange={(e) => { setStationSearchInput(e.target.value); setShowStationDropdown(true); if (!e.target.value) setStationName(''); }}
                onFocus={() => setShowStationDropdown(true)}
                placeholder={`Click to see all stations or type to search... (${stations.length} available)`}
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                disabled={loadingStations}
              />
              {showStationDropdown && loadingStations && (
                <div className="absolute z-50 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg p-4 text-sm text-gray-500 text-center">
                  <div className="flex items-center justify-center gap-2"><SpinnerSVG /> Loading stations...</div>
                </div>
              )}
              {showStationDropdown && !loadingStations && filteredStations.length > 0 && (
                <div className="absolute z-50 w-full mt-1 bg-white border-2 border-blue-300 rounded-lg shadow-2xl max-h-80 overflow-y-auto">
                  <div className="sticky top-0 bg-blue-50 px-4 py-2 text-xs font-semibold text-blue-800 border-b-2 border-blue-200 z-10">
                    Showing {Math.min(100, filteredStations.length)} of {filteredStations.length} stations
                  </div>
                  {filteredStations.slice(0, 100).map((s, i) => (
                    <button key={i} onClick={() => handleStationSelect(s)}
                      className="w-full text-left px-4 py-2.5 hover:bg-blue-50 active:bg-blue-100 border-b border-gray-100 last:border-b-0 text-sm transition-colors">
                      <span className="block truncate">{s}</span>
                    </button>
                  ))}
                  {filteredStations.length > 100 && (
                    <div className="sticky bottom-0 px-4 py-2 text-xs font-medium text-gray-600 bg-yellow-50 border-t-2 border-yellow-200">
                      ⚠️ {filteredStations.length - 100} more stations available. Type to filter.
                    </div>
                  )}
                </div>
              )}
              {showStationDropdown && !loadingStations && filteredStations.length === 0 && (
                <div className="absolute z-50 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg p-4 text-sm text-gray-500 text-center">
                  {stationSearchInput ? 'No stations match your search' : 'No stations available'}
                </div>
              )}
              {stationSearchInput && (
                <button onClick={() => { setStationSearchInput(''); setStationName(''); setShowStationDropdown(false); }}
                  className="absolute right-3 top-9 text-gray-400 hover:text-gray-600">
                  <X className="h-4 w-4" />
                </button>
              )}
              <p className="mt-1 text-xs text-gray-500">
                {loadingStations ? 'Loading stations...' : stationName ? `✓ Selected: ${stationName}` : `Click to view all ${stations.length} stations or type to filter`}
              </p>
            </div>

            {/* Station CPIDs */}
            {stationName && stationCpids.length > 0 && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Select Charge Points from Station (Optional)</label>
                <div className="border border-gray-300 rounded-lg p-4 bg-gray-50 max-h-80 overflow-y-auto">
                  <div className="flex gap-2 mb-3 pb-3 border-b border-gray-300">
                    <button type="button" onClick={() => setSelectedStationCpids(stationCpids.map((c) => c.cpid))}
                      className="px-3 py-1.5 text-sm bg-blue-100 text-blue-700 rounded hover:bg-blue-200 font-medium">
                      Select All ({stationCpids.length})
                    </button>
                    <button type="button" onClick={() => setSelectedStationCpids([])}
                      className="px-3 py-1.5 text-sm bg-gray-200 text-gray-700 rounded hover:bg-gray-300 font-medium">
                      Deselect All
                    </button>
                  </div>
                  <div className="space-y-2">
                    {stationCpids.map((info, i) => (
                      <label key={i} className="flex items-center space-x-3 p-2 hover:bg-white rounded cursor-pointer transition-colors">
                        <input type="checkbox" checked={selectedStationCpids.includes(info.cpid)}
                          onChange={() => setSelectedStationCpids((p) => p.includes(info.cpid) ? p.filter((c) => c !== info.cpid) : [...p, info.cpid])}
                          className="w-4 h-4 text-blue-600 border-gray-300 rounded focus:ring-blue-500" />
                        <span className="text-sm text-gray-700">{info.displayName}</span>
                      </label>
                    ))}
                  </div>
                </div>
                <p className="mt-1 text-xs text-gray-500">
                  {loadingStationCpids ? 'Loading charge points...'
                    : selectedStationCpids.length > 0
                    ? `✓ Selected ${selectedStationCpids.length} CPID${selectedStationCpids.length > 1 ? 's' : ''}: ${selectedStationCpids.join(', ')}`
                    : `Select specific charge point(s) or leave empty to download all ${stationCpids.length} CPIDs from this station`}
                </p>
              </div>
            )}
            {stationName && stationCpids.length === 0 && !loadingStationCpids && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-3 text-sm text-yellow-800">⚠️ No charge points found for this station.</div>
            )}

            {/* OEM Filter */}
            <div className="relative" ref={oemDropdownRef}>
              <label className="block text-sm font-medium text-gray-700 mb-2">OR Filter by OEM Manufacturer (Optional)</label>
              <input
                type="text"
                value={oemSearchInput}
                onChange={(e) => { setOemSearchInput(e.target.value); setShowOemDropdown(true); if (!e.target.value) setOemName(''); }}
                onFocus={() => setShowOemDropdown(true)}
                placeholder="Click to see all OEMs or type to search..."
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                disabled={loadingOems || !!stationName}
              />
              {showOemDropdown && loadingOems && (
                <div className="absolute z-50 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg p-4 text-sm text-gray-500 text-center">
                  <div className="flex items-center justify-center gap-2"><SpinnerSVG /> Loading OEMs...</div>
                </div>
              )}
              {showOemDropdown && !loadingOems && filteredOems.length > 0 && (
                <div className="absolute z-50 w-full mt-1 bg-white border-2 border-green-300 rounded-lg shadow-2xl max-h-80 overflow-y-auto">
                  <div className="sticky top-0 bg-green-50 px-4 py-2 text-xs font-semibold text-green-800 border-b-2 border-green-200 z-10">
                    {filteredOems.length} OEM Manufacturers Available
                  </div>
                  {filteredOems.map((o, i) => (
                    <button key={i} onClick={() => handleOemSelect(o)}
                      className="w-full text-left px-4 py-2.5 hover:bg-green-50 active:bg-green-100 border-b border-gray-100 last:border-b-0 text-sm transition-colors">
                      <span className="block truncate">{o}</span>
                    </button>
                  ))}
                </div>
              )}
              {showOemDropdown && !loadingOems && filteredOems.length === 0 && (
                <div className="absolute z-50 w-full mt-1 bg-white border border-gray-300 rounded-lg shadow-lg p-4 text-sm text-gray-500 text-center">
                  {oemSearchInput ? 'No OEMs match your search' : 'No OEMs available'}
                </div>
              )}
              {oemSearchInput && (
                <button onClick={() => { setOemSearchInput(''); setOemName(''); setShowOemDropdown(false); }}
                  className="absolute right-3 top-9 text-gray-400 hover:text-gray-600">
                  <X className="h-4 w-4" />
                </button>
              )}
              <p className="mt-1 text-xs text-gray-500">
                {loadingOems ? 'Loading OEMs...' : oemName ? `✓ Selected: ${oemName}` : `Click to view all ${oems.length} OEM manufacturers (disabled when station is selected)`}
              </p>
            </div>

            {/* OEM CPIDs */}
            {oemName && oemCpids.length > 0 && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">Select Charge Points from OEM (Optional)</label>
                <div className="border border-gray-300 rounded-lg p-4 bg-gray-50 max-h-80 overflow-y-auto">
                  <div className="flex gap-2 mb-3 pb-3 border-b border-gray-300">
                    <button type="button" onClick={() => setSelectedOemCpids(oemCpids.map((c) => c.cpid))}
                      className="px-3 py-1.5 text-sm bg-green-100 text-green-700 rounded hover:bg-green-200 font-medium">
                      Select All ({oemCpids.length})
                    </button>
                    <button type="button" onClick={() => setSelectedOemCpids([])}
                      className="px-3 py-1.5 text-sm bg-gray-200 text-gray-700 rounded hover:bg-gray-300 font-medium">
                      Deselect All
                    </button>
                  </div>
                  <div className="space-y-2">
                    {oemCpids.map((info, i) => (
                      <label key={i} className="flex items-center space-x-3 p-2 hover:bg-white rounded cursor-pointer transition-colors">
                        <input type="checkbox" checked={selectedOemCpids.includes(info.cpid)}
                          onChange={() => setSelectedOemCpids((p) => p.includes(info.cpid) ? p.filter((c) => c !== info.cpid) : [...p, info.cpid])}
                          className="w-4 h-4 text-green-600 border-gray-300 rounded focus:ring-green-500" />
                        <span className="text-sm text-gray-700">{info.displayName}</span>
                      </label>
                    ))}
                  </div>
                </div>
                <p className="mt-1 text-xs text-gray-500">
                  {loadingOemCpids ? 'Loading charge points...'
                    : selectedOemCpids.length > 0
                    ? `✓ Selected ${selectedOemCpids.length} CPID${selectedOemCpids.length > 1 ? 's' : ''}: ${selectedOemCpids.join(', ')}`
                    : `Select specific charge point(s) or leave empty to download all ${oemCpids.length} CPIDs from ${oemName}`}
                </p>
              </div>
            )}
            {oemName && oemCpids.length === 0 && !loadingOemCpids && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-3 text-sm text-yellow-800">⚠️ No charge points found for this OEM.</div>
            )}

            {/* CPID Input */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">OR Filter by Charge Point ID (Optional)</label>
              <input
                type="text"
                value={cpid}
                onChange={(e) => {
                  setCpid(e.target.value);
                  if (e.target.value) {
                    setStationName(''); setStationSearchInput(''); setShowStationDropdown(false); setStationCpids([]); setSelectedStationCpids([]);
                    setOemName(''); setOemSearchInput(''); setShowOemDropdown(false); setOemCpids([]); setSelectedOemCpids([]);
                  }
                }}
                placeholder="e.g., 100028 or ocpp_100028"
                className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                disabled={!!stationName || !!oemName}
              />
              <p className="mt-1 text-xs text-gray-500">Enter a specific CPID (disabled when station or OEM is selected)</p>
            </div>

            {/* Quick Date Range */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Quick Date Range</label>
              <div className="flex flex-wrap gap-2">
                {[7, 15, 30, 60].map((d) => (
                  <button key={d} onClick={() => handleQuickDateRange(d)}
                    className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 text-sm font-medium">
                    Last {d} Days
                  </button>
                ))}
              </div>
            </div>

            {/* Date picker */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">Select Date or Date Range (Custom)</label>
              <div className="relative">
                <input
                  type="text"
                  readOnly
                  value={selectedDate && selectedEndDate ? `${formatDate(selectedDate)} - ${formatDate(selectedEndDate)}` : selectedDate ? formatDate(selectedDate) : ''}
                  placeholder="Click to select date"
                  onClick={() => setShowCalendar(true)}
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent cursor-pointer"
                />
                <Calendar className="absolute right-3 top-2.5 h-5 w-5 text-gray-400 pointer-events-none" />
              </div>
            </div>

            {/* Download Format */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-3">Download Format</label>
              <div className="flex gap-4">
                {(['separate', 'merged'] as const).map((f) => (
                  <label key={f} className="flex items-center cursor-pointer">
                    <input type="radio" value={f} checked={downloadFormat === f} onChange={() => setDownloadFormat(f)}
                      className="w-4 h-4 text-blue-600 border-gray-300 focus:ring-blue-500" />
                    <span className="ml-2 text-sm text-gray-700">
                      <span className="font-medium">{f === 'separate' ? 'Separate Files' : 'Merged by CPID'}</span>
                      <span className="block text-xs text-gray-500">
                        {f === 'separate' ? 'One CSV file per CPID per date' : 'One CSV file per CPID (all dates combined)'}
                      </span>
                    </span>
                  </label>
                ))}
              </div>
            </div>

            {/* Error */}
            {error && (
              <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded">{error}</div>
            )}

            {/* Fetch Button */}
            <div className="flex gap-3">
              <button
                onClick={handleFetchData}
                disabled={!selectedDate || isLoading}
                className={`flex items-center gap-2 px-6 py-2 rounded-lg font-medium ${!selectedDate || isLoading ? 'bg-gray-300 text-gray-500 cursor-not-allowed' : 'bg-blue-600 text-white hover:bg-blue-700'}`}
              >
                <Download className="h-4 w-4" />
                {isLoading ? 'Downloading...' : 'Fetch Data'}
              </button>
              {selectedDate && (
                <button
                  onClick={() => {
                    setSelectedDate(null); setSelectedEndDate(null); setCpid('');
                    setStationName(''); setStationSearchInput(''); setShowStationDropdown(false); setStationCpids([]); setSelectedStationCpids([]);
                    setOemName(''); setOemSearchInput(''); setShowOemDropdown(false); setOemCpids([]); setSelectedOemCpids([]);
                    setError('');
                  }}
                  className="px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
                >Clear All</button>
              )}
            </div>
          </div>
        </div>

        {/* Instructions */}
        <div className="mt-6 bg-blue-50 border border-blue-200 rounded-lg p-4">
          <h3 className="font-semibold text-blue-900 mb-2">Instructions:</h3>
          <ul className="text-sm text-blue-800 space-y-1 list-disc list-inside">
            <li><strong>Station Filter:</strong> Select a station name to see all charge points at that location</li>
            <li><strong>Station CPID Checkboxes:</strong> After selecting a station, check specific charge point(s) or leave all unchecked for all CPIDs</li>
            <li><strong>OEM Filter:</strong> Or select an OEM manufacturer to see all charge points from that brand</li>
            <li><strong>OEM CPID Checkboxes:</strong> After selecting an OEM, check specific charge point(s) or leave all unchecked</li>
            <li><strong>Manual CPID Filter:</strong> Or enter a specific Charge Point ID directly</li>
            <li><strong>Date Range:</strong> Use quick buttons (Last 7, 15, 30, 60 days) or click the date input to open calendar</li>
            <li><strong>Drag to Select:</strong> In the calendar, click and drag across dates to select a range</li>
            <li><strong>Download Format:</strong> "Separate Files" = one CSV per CPID per date; "Merged by CPID" = one CSV per CPID with all dates combined</li>
            <li>Leave all filters empty to download all logs for the selected date range</li>
          </ul>
        </div>
      </main>

      {/* Calendar Modal */}
      {showCalendar && (
        <div className="fixed inset-0 backdrop-blur-sm flex items-center justify-center z-50" onMouseUp={() => setIsDragging(false)}>
          <div className="bg-white rounded-2xl shadow-2xl p-8 max-w-4xl w-full mx-4 border border-gray-200">
            <div className="flex justify-between items-center mb-6">
              <div>
                <h3 className="text-2xl font-bold text-gray-900 mb-1">Select Date Range</h3>
                <p className="text-sm text-gray-500">Click and drag to select multiple days</p>
              </div>
              <button onClick={() => { setShowCalendar(false); setIsDragging(false); }}
                className="text-gray-400 hover:text-gray-600 hover:bg-gray-100 rounded-full p-2 transition-colors">
                <X className="h-6 w-6" />
              </button>
            </div>

            <div className="flex items-center justify-between mb-8 bg-gray-50 rounded-xl p-4">
              <button onClick={() => setCurrentMonth(new Date(currentMonth.getFullYear(), currentMonth.getMonth() - 1))}
                className="p-3 hover:bg-white rounded-lg transition-colors shadow-sm hover:shadow text-gray-700 font-semibold">
                ← Previous
              </button>
              <div className="flex gap-12">
                <h4 className="text-lg font-bold text-gray-800">{currentMonth.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</h4>
                <h4 className="text-lg font-bold text-gray-800">{new Date(currentMonth.getFullYear(), currentMonth.getMonth() + 1).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</h4>
              </div>
              <button onClick={() => setCurrentMonth(new Date(currentMonth.getFullYear(), currentMonth.getMonth() + 1))}
                className="p-3 hover:bg-white rounded-lg transition-colors shadow-sm hover:shadow text-gray-700 font-semibold">
                Next →
              </button>
            </div>

            <div className="grid grid-cols-2 gap-10">
              {[currentMonth, new Date(currentMonth.getFullYear(), currentMonth.getMonth() + 1)].map((m, i) => (
                <div key={i}>
                  <div className="grid grid-cols-7 gap-2 mb-3">
                    {['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'].map((d) => (
                      <div key={d} className="text-center text-xs font-bold text-gray-500 uppercase tracking-wider p-2">{d}</div>
                    ))}
                  </div>
                  {renderCalendarForMonth(m)}
                </div>
              ))}
            </div>

            <div className="flex justify-between items-center mt-8 pt-6 border-t border-gray-200">
              <div className="text-sm">
                {selectedDate && selectedEndDate ? (
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center px-3 py-1.5 rounded-lg bg-blue-100 text-blue-800 font-medium">{formatDate(selectedDate)}</span>
                    <span className="text-gray-400">→</span>
                    <span className="inline-flex items-center px-3 py-1.5 rounded-lg bg-blue-100 text-blue-800 font-medium">{formatDate(selectedEndDate)}</span>
                  </div>
                ) : selectedDate ? (
                  <span className="inline-flex items-center px-3 py-1.5 rounded-lg bg-blue-100 text-blue-800 font-medium">{formatDate(selectedDate)}</span>
                ) : (
                  <span className="text-gray-400 italic">No date selected — click and drag to select</span>
                )}
              </div>
              <div className="flex gap-3">
                {selectedDate && (
                  <button onClick={() => { setSelectedDate(null); setSelectedEndDate(null); setIsDragging(false); }}
                    className="px-6 py-3 border-2 border-gray-300 text-gray-700 rounded-xl hover:bg-gray-50 font-semibold shadow-md hover:shadow-lg transition-all">
                    Clear Selection
                  </button>
                )}
                <button onClick={() => { setShowCalendar(false); setIsDragging(false); }}
                  className="px-8 py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white rounded-xl hover:from-blue-600 hover:to-blue-700 font-semibold shadow-lg hover:shadow-xl transition-all">
                  Done
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default GetLogsPage;
