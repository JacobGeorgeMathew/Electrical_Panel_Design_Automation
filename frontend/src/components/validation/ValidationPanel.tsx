import React, {useEffect, useState} from 'react';
import { useProjectStore } from '../../stores/projectStore';
import {fetchValidation} from '../../api/client';
import type {ThermalScreen} from '../../types/thermal';
import { ShieldCheck, AlertOctagon, AlertTriangle, Thermometer, CheckCircle2 } from 'lucide-react';

export const ValidationPanel: React.FC = () => {
  const { pdm, projectId, currentRevisionId, selectObject, setActiveTab } = useProjectStore();
  const [thermal, setThermal] = useState<{scope: string; screen?: ThermalScreen; error?: string} | null>(null);
  const scope = JSON.stringify([projectId, currentRevisionId]);
  useEffect(() => {
    if (!projectId || !currentRevisionId || !pdm) return;
    const controller = new AbortController();
    setThermal(null);
    fetchValidation(projectId, controller.signal).then(report => {
      if (controller.signal.aborted) return;
      if (report.project_id !== projectId || report.revision_id !== currentRevisionId) {
        setThermal({scope, error: 'Thermal details for the displayed revision are unavailable.'});
      } else {
        setThermal({scope, screen: report.thermal_screen,
          error: report.thermal_screen ? undefined : 'Saved thermal details are unavailable.'});
      }
    }).catch(() => {
      if (!controller.signal.aborted) setThermal({scope, error: 'Saved thermal details could not be loaded.'});
    });
    return () => controller.abort();
  }, [projectId, currentRevisionId, pdm, scope]);

  if (!pdm) {
    return (
      <div className="p-12 text-center text-slate-500 font-mono text-sm">
        No validation report available. Click "Generate Design" to run the physical validation engine.
      </div>
    );
  }

  const violations = pdm.validation_results || [];
  const totalHeat = pdm.total_heat_loss_watts;
  const thermalLimit = pdm.validation_policy?.thermal_density_limit_w_per_l ?? 0.45;
  const volume = pdm.enclosure_width*pdm.enclosure_height*pdm.enclosure_depth/1_000_000;
  const actualDensity = volume > 0 && Number.isFinite(totalHeat) && totalHeat >= 0
    ? totalHeat/Math.max(1, volume) : NaN;
  const savedThermal = thermal?.scope === scope ? thermal : null;

  const handleViolationClick = (objId: string) => {
    if (objId && objId !== 'ENCLOSURE') {
      selectObject(objId);
      setActiveTab('layout2d');
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-6">
      {/* Header Summary Card */}
      <div className="flex items-center justify-between bg-slate-900 border border-slate-800 p-6 rounded-2xl shadow-xl">
        <div className="space-y-1">
          <div className="flex items-center space-x-2">
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
            <h2 className="text-xl font-bold text-slate-100">Physical & Thermal Design Validation</h2>
          </div>
          <p className="text-xs text-slate-400">
            Simplified geometry, identity, and thermal-density checks for this prototype design
          </p>
          <p className="text-xs text-amber-300">
            Required engineering checks may remain unresolved. This report does not authorize publication or establish manufacturing or standards certification.
          </p>
        </div>

        <div className="flex items-center space-x-4">
          <div className="p-3 bg-slate-950 border border-slate-800 rounded-xl space-y-0.5 text-right">
            <div className="text-[10px] text-slate-400 font-mono">Nominal catalog loss</div>
            <div className="text-base font-bold font-mono text-amber-400">{Number.isFinite(totalHeat) && totalHeat >= 0 ? `${totalHeat} W` : 'Unavailable'}</div>
          </div>
          <div className="p-3 bg-slate-950 border border-slate-800 rounded-xl space-y-0.5 text-right">
            <div className="text-[10px] text-slate-400 font-mono">Thermal Density</div>
            <div className="text-base font-bold font-mono text-amber-400">
              {Number.isFinite(actualDensity) ? `${actualDensity.toFixed(6)} W/L` : 'Unavailable'}
            </div>
            <div className="text-[10px] text-slate-500">Prototype limit {thermalLimit} W/L</div>
          </div>
        </div>
      </div>

      <section aria-label="Thermal screening explanation" className="bg-slate-900 border border-amber-500/30 rounded-2xl p-6 space-y-3 text-sm text-slate-300">
        <h3 className="font-bold text-amber-300 flex items-center gap-2"><Thermometer className="w-5 h-5" />Thermal screening: UNRESOLVED</h3>
        <p>W/L compares nominal catalog losses with enclosure volume under the saved prototype policy. A value below the limit does not establish a safe internal temperature.</p>
        <p>Temperature estimate unavailable. M08 applicability, reference values and tolerances await qualified review. Simple screening does not validate temperature rise, hotspots or standards compliance.</p>
        <p>Required inputs include external ambient, actual component loads, exact catalog loss conditions, a complete conductor/contact/device loss ledger, enclosure configuration, exposure and heat-transfer data, and sensitive-device temperature limits.</p>
        <p className="text-xs text-slate-400">Saved revision details describe the generated snapshot. Workspace edits do not recalculate this assessment.</p>
        {savedThermal?.screen ? <>
          <p>Matched catalog loss subtotal: {savedThermal.screen.catalog_loss_subtotal_w === null ? 'unavailable' : `${savedThermal.screen.catalog_loss_subtotal_w} W`} (partial device subtotal).</p>
          <ul className="list-disc pl-5 space-y-1">
            {savedThermal.screen.unresolved.map((item, index) => <li key={`${item.code}:${item.reference_id}:${index}`}>
              <span className="font-mono text-xs">{item.reference_id}: </span>{item.message}
            </li>)}
          </ul>
          <ul className="list-disc pl-5 text-xs text-slate-400 space-y-1">
            {savedThermal.screen.assumptions.map(text => <li key={text}>{text}</li>)}
          </ul>
        </> : <p className="text-amber-300">{savedThermal?.error || 'No thermal input assessment is loaded for this revision; missing data remains unresolved.'}</p>}
      </section>

      {/* Validation Checks Table / List */}
      <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden shadow-lg space-y-4 p-6">
        <h3 className="text-sm font-bold text-slate-200">Rule Violation Reports ({violations.length})</h3>

        {violations.length === 0 ? (
          <div className="p-8 bg-emerald-500/10 border border-emerald-500/20 rounded-xl flex items-center space-x-3 text-emerald-300">
            <CheckCircle2 className="w-6 h-6 flex-shrink-0" />
            <div>
              <div className="font-semibold text-sm">No violations reported by the implemented physical checks.</div>
              <div className="text-xs text-emerald-400/80">
                No critical component overlap or boundary issues were reported by the implemented checks.
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {violations.map((v: any, idx: number) => (
              <div
                key={idx}
                onClick={() => handleViolationClick(v.object_a)}
                className={`p-4 rounded-xl border flex items-center justify-between cursor-pointer transition-all hover:scale-[1.005] ${
                  v.severity === 'CRITICAL'
                    ? 'bg-rose-500/10 border-rose-500/30 text-rose-200'
                    : 'bg-amber-500/10 border-amber-500/30 text-amber-200'
                }`}
              >
                <div className="flex items-center space-x-3">
                  {v.severity === 'CRITICAL' ? (
                    <AlertOctagon className="w-5 h-5 text-rose-400 flex-shrink-0" />
                  ) : (
                    <AlertTriangle className="w-5 h-5 text-amber-400 flex-shrink-0" />
                  )}
                  <div>
                    <div className="font-semibold text-xs flex items-center space-x-2">
                      <span>[{v.type}]</span>
                      <span className="text-slate-100">{v.message}</span>
                    </div>
                    <div className="text-[10px] opacity-75 font-mono mt-0.5">
                      Required: {v.required_value}{v.unit} • Actual: {v.actual_value}{v.unit}
                    </div>
                  </div>
                </div>

                <button className="px-3 py-1 bg-slate-900 border border-slate-700 text-slate-300 rounded-lg text-xs font-mono hover:bg-slate-800">
                  Locate & Zoom
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
