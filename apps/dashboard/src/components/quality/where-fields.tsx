import * as React from 'react'
import { useQuery } from '@tanstack/react-query'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { fetchProjects } from '@/lib/projects'
import { fetchQualityOptions } from '@/lib/quality'
import type { AppScope } from '@/lib/scope-types'

// QC-01: which project, site and room a check or a set of cubes is for. The top bar's project and site when picked;
// only what the API offers (GET /quality/options), so nothing is offered that it would refuse.

const NONE = 'none'

export function useWhere(open: boolean, scope: AppScope) {
  const scopedProject = scope.mode === 'project' || scope.mode === 'site' ? scope.projectId : ''
  const scopedSite = scope.mode === 'site' ? scope.siteId : ''
  const [projectId, setProjectId] = React.useState(scopedProject)
  const [siteId, setSiteId] = React.useState(scopedSite)
  const [placeId, setPlaceId] = React.useState('')
  React.useEffect(() => {
    if (open) { setProjectId(scopedProject); setSiteId(scopedSite); setPlaceId('') }
  }, [open, scopedProject, scopedSite])
  const { data: projects = [] } = useQuery({ queryKey: ['scope-projects'], queryFn: fetchProjects, enabled: open, staleTime: 60_000 })
  React.useEffect(() => {
    if (open && !projectId && projects.length === 1) setProjectId(projects[0].id)
  }, [open, projectId, projects])
  const { data: options } = useQuery({ queryKey: ['quality', 'options', projectId], queryFn: () => fetchQualityOptions(projectId), enabled: open && !!projectId, staleTime: 60_000 })
  React.useEffect(() => {
    if (open && !siteId && options?.sites.length === 1) setSiteId(options.sites[0].id)
  }, [open, siteId, options])
  return { projectId, setProjectId, siteId, setSiteId, placeId, setPlaceId, projects, options, scopedProject, scopedSite }
}

export function WhereFields({ where: w }: { where: ReturnType<typeof useWhere> }) {
  const places = (w.options?.places ?? []).filter((p) => !w.siteId || !p.site_id || p.site_id === w.siteId)
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {!w.scopedProject && w.projects.length !== 1 && (
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label>Project</Label>
          <Select value={w.projectId} onValueChange={(v) => { w.setProjectId(v); w.setSiteId(''); w.setPlaceId('') }}>
            <SelectTrigger aria-label="Project"><SelectValue placeholder="Pick a project" /></SelectTrigger>
            <SelectContent>{w.projects.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}</SelectContent>
          </Select>
        </div>
      )}
      {!w.scopedSite && (w.options?.sites.length ?? 0) > 1 && (
        <div className="flex flex-col gap-1.5">
          <Label>Site</Label>
          <Select value={w.siteId || NONE} onValueChange={(v) => { w.setSiteId(v === NONE ? '' : v); w.setPlaceId('') }}>
            <SelectTrigger aria-label="Site"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE}>Whole project</SelectItem>
              {w.options?.sites.map((s) => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      )}
      {places.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <Label>Floor or room</Label>
          <Select value={w.placeId || NONE} onValueChange={(v) => w.setPlaceId(v === NONE ? '' : v)}>
            <SelectTrigger aria-label="Floor or room"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE}>Not said</SelectItem>
              {places.map((p) => <SelectItem key={p.id} value={p.id}>{p.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      )}
    </div>
  )
}
