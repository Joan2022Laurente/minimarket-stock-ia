import React from 'react';
import { Cpu } from 'lucide-react';
import { PrediccionesSummary } from '../../../types/prediccion';

interface PrediccionesKpiGridProps {
  summary: PrediccionesSummary | null;
  reponerCount: number;
  totalUnidadesReponer: number;
}

export const PrediccionesKpiGrid: React.FC<PrediccionesKpiGridProps> = ({
  summary,
  reponerCount,
  totalUnidadesReponer,
}) => {
  const hasRealMetrics =
    typeof summary?.wape_score === 'number' && typeof summary?.mae_score === 'number';
  const wape = hasRealMetrics ? Number(summary!.wape_score) : null;
  const mae = hasRealMetrics ? Number(summary!.mae_score) : null;
  const precision = wape !== null ? Math.max(0, 100 - wape) : null;

  const trainedLabel = summary?.ultimo_entrenamiento
    ? new Date(summary.ultimo_entrenamiento).toLocaleString('es-PE', {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'Sin entrenamiento registrado';

  const statusBadge = {
    disponible: { label: '● Modelo vigente', classes: 'text-[#34D399] border-[#34D399]/30' },
    desactualizado: { label: '● Modelo antiguo', classes: 'text-[#FFD21F] border-[#FFD21F]/30' },
    datos_sinteticos: { label: '● Fixture sintético', classes: 'text-[#FFD21F] border-[#FFD21F]/30' },
    sin_entrenar: { label: '○ Sin modelo validado', classes: 'text-[#8E8E93] border-white/[0.1]' },
  }[summary?.estado_modelo || 'sin_entrenar'];

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
      <div className="bg-[#141416] rounded-card border border-white/[0.08] p-6 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-2 pb-3">
          <span className="text-xs font-bold text-[#8E8E93] uppercase tracking-wider">
            Precisión del Modelo
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-[#1C1C1F] text-[#34D399] text-[11px] font-extrabold whitespace-nowrap">
            {wape !== null ? `WAPE ${wape.toFixed(2)}%` : 'Sin evaluar'}
          </span>
        </div>
        <div className="py-2">
          <div className="text-4xl font-extrabold text-white font-sans">
            {precision !== null ? `${precision.toFixed(1)}%` : 'N/D'}
          </div>
          <p className="text-xs text-[#8E8E93] mt-1 font-mono">
            {precision !== null
              ? 'Exactitud evaluada (100% − WAPE)'
              : 'Ejecute el job batch con historial real'}
          </p>
        </div>
        <div className="mt-3 h-2 rounded-full bg-[#1C1C1F] overflow-hidden">
          <div
            className="h-full rounded-full bg-[#34D399] transition-all duration-500"
            style={{ width: `${precision !== null ? Math.min(100, precision) : 0}%` }}
          />
        </div>
      </div>

      <div className="bg-[#141416] rounded-card border border-white/[0.08] p-6 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-2 pb-3">
          <span className="text-xs font-bold text-[#8E8E93] uppercase tracking-wider">
            Desviación Media (MAE)
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-[#1C1C1F] text-[#8E8E93] text-[11px] font-mono whitespace-nowrap">
            {summary?.origen_datos ? `Origen: ${summary.origen_datos}` : 'Sin artefacto'}
          </span>
        </div>
        <div className="py-2">
          <div className="text-4xl font-extrabold text-white font-mono">
            {mae !== null ? `${mae.toFixed(2)} u` : 'N/D'}
          </div>
          <p className="text-xs text-[#8E8E93] mt-1">
            {mae !== null ? 'desviación media diaria por SKU' : 'sin métricas validadas disponibles'}
          </p>
        </div>
        <div className="mt-3 h-2 rounded-full bg-[#1C1C1F] overflow-hidden">
          <div
            className="h-full rounded-full bg-[#FFD21F] transition-all duration-500"
            style={{ width: `${mae !== null ? Math.min(100, Math.max(4, (mae / 3.8) * 100)) : 0}%` }}
          />
        </div>
      </div>

      <div className="bg-[#141416] rounded-card border border-white/[0.08] p-6 flex flex-col justify-between min-w-0">
        <div className="flex items-center justify-between gap-2 pb-3">
          <span className="text-xs font-bold text-[#8E8E93] uppercase tracking-wider">
            SKUs Monitoreados
          </span>
          <span
            className={`px-2.5 py-0.5 rounded-full bg-[#1C1C1F] border text-[11px] font-bold whitespace-nowrap ${statusBadge.classes}`}
          >
            {statusBadge.label}
          </span>
        </div>
        <div className="py-2">
          <div className="flex items-baseline gap-3">
            <span className="text-4xl font-extrabold text-white font-sans">
              {summary?.total_productos ?? 0}
            </span>
            {reponerCount > 0 && (
              <span className="text-xs font-bold text-[#FF4A15]">
                {reponerCount} por reponer (+{totalUnidadesReponer} u)
              </span>
            )}
          </div>
          <p className="text-xs text-[#8E8E93] mt-1">productos con proyección disponible</p>
        </div>
        <div className="mt-3 flex items-center gap-2 text-[11px] text-[#8E8E93] font-mono">
          <Cpu className="w-3.5 h-3.5 text-[#FF4A15] shrink-0" />
          <span className="truncate">Último lote: {trainedLabel}</span>
        </div>
      </div>
    </div>
  );
};
