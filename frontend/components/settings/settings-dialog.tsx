'use client'

import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuth } from '@/components/auth/auth-gate'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { settingsApi, type ModelConfig, type QuerySettings, type TreeSettings } from '@/lib/api'
import { AccountSettings } from './account-settings'
import { SelectRow, SliderRow, SwitchRow } from './setting-rows'

interface SettingsDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** The settings are shared, so only an admin sees them. Everyone else can change their own account. */
export function SettingsDialog({ open, onOpenChange }: SettingsDialogProps) {
  const { user } = useAuth()

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90dvh] max-w-2xl flex-col">
        <DialogHeader className="text-left">
          <DialogTitle>Settings</DialogTitle>
          <DialogDescription>
            {user.is_admin ? 'Everything except your account applies to all users.' : 'Manage your account.'}
          </DialogDescription>
        </DialogHeader>
        {user.is_admin ? <AllSettings onClose={() => onOpenChange(false)} /> : (
          <div className="-mr-4 overflow-y-auto pr-4 scrollbar-thin"><AccountSettings /></div>
        )}
      </DialogContent>
    </Dialog>
  )
}

interface SharedSettings {
  tree: TreeSettings
  query: QuerySettings
  model: ModelConfig
}

function AllSettings({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState('documents')
  const [settings, setSettings] = useState<SharedSettings | null>(null) // null until loaded
  const [error, setError] = useState('')
  const [isSaving, setIsSaving] = useState(false)

  const load = async () => {
    setError('')
    try {
      const [tree, query, model] = await Promise.all([
        settingsApi.getTreeSettings(),
        settingsApi.getQuerySettings(),
        settingsApi.getModelConfig(),
      ])
      setSettings({ tree, query, model })
    } catch (e: any) {
      setError(e.message)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const save = async () => {
    if (!settings) return
    setIsSaving(true)
    try {
      await Promise.all([
        settingsApi.updateTreeSettings(settings.tree),
        settingsApi.updateQuerySettings(settings.query),
        settingsApi.updateModelConfig(settings.model),
      ])
      toast.success('Settings saved')
      onClose()
    } catch (e: any) {
      toast.error(`Could not save the settings: ${e.message}`)
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <Tabs value={tab} onValueChange={setTab} className="flex min-h-0 flex-col">
      <TabsList className="grid shrink-0 grid-cols-4">
        <TabsTrigger value="documents">Documents</TabsTrigger>
        <TabsTrigger value="answers">Answers</TabsTrigger>
        <TabsTrigger value="model">Model</TabsTrigger>
        <TabsTrigger value="account">Account</TabsTrigger>
      </TabsList>

      <div className="-mr-4 min-h-0 overflow-y-auto pb-1 pr-4 pt-4 scrollbar-thin">
        <TabsContent value="account" className="mt-0"><AccountSettings /></TabsContent>
        {tab !== 'account' && !settings && (
          error ? (
            <div role="alert" className="space-y-3 py-8 text-center text-sm">
              <p>{error}</p>
              <Button size="sm" onClick={load}>Try again</Button>
            </div>
          ) : <Loader2 className="mx-auto my-8 h-6 w-6 animate-spin text-muted-foreground" />
        )}
        {settings && (
          <>
            <TabsContent value="documents" className="mt-0">
              <TreeFields value={settings.tree} onChange={(tree) => setSettings({ ...settings, tree })} />
            </TabsContent>
            <TabsContent value="answers" className="mt-0">
              <AnswerFields value={settings.query} onChange={(query) => setSettings({ ...settings, query })} />
            </TabsContent>
            <TabsContent value="model" className="mt-0">
              <ModelFields value={settings.model} onChange={(model) => setSettings({ ...settings, model })} />
            </TabsContent>
          </>
        )}
      </div>

      {/* The account forms have their own buttons */}
      {tab !== 'account' && (
        <div className="flex shrink-0 justify-end gap-2 border-t pt-4">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={save} disabled={!settings || isSaving}>Save</Button>
        </div>
      )}
    </Tabs>
  )
}

interface FieldsProps<T> {
  value: T
  onChange: (value: T) => void
}

function TreeFields({ value, onChange }: FieldsProps<TreeSettings>) {
  const set = (change: Partial<TreeSettings>) => onChange({ ...value, ...change })
  return (
    <div className="divide-y">
      <SliderRow
        label="Pages to check for a table of contents"
        hint="Only the first pages are searched for one."
        value={value.toc_check_page_num}
        onChange={(toc_check_page_num) => set({ toc_check_page_num })}
        min={5}
        max={50}
        step={5}
      />
      <SliderRow
        label="Pages per section"
        hint="Longer sections are split."
        value={value.max_page_num_each_node}
        onChange={(max_page_num_each_node) => set({ max_page_num_each_node })}
        min={1}
        max={50}
      />
      <SliderRow
        label="Tokens per section"
        hint="Sections with more text than this are split."
        value={value.max_token_num_each_node}
        onChange={(max_token_num_each_node) => set({ max_token_num_each_node })}
        min={1000}
        max={50000}
        step={1000}
      />
      <SliderRow
        label="Levels of sections"
        hint="How deep sections can sit inside each other."
        value={value.max_tree_depth}
        onChange={(max_tree_depth) => set({ max_tree_depth })}
        min={2}
        max={10}
      />
      <SliderRow
        label="Retries"
        hint="How often a failed request to OpenAI is repeated."
        value={value.max_retry}
        onChange={(max_retry) => set({ max_retry })}
        min={1}
        max={10}
      />
      <SwitchRow
        label="Section IDs"
        hint="Give every section its own ID."
        checked={value.if_add_node_id}
        onChange={(if_add_node_id) => set({ if_add_node_id })}
      />
      <SwitchRow
        label="Section summaries"
        hint="Write a summary of every section. This costs extra."
        checked={value.if_add_node_summary}
        onChange={(if_add_node_summary) => set({ if_add_node_summary })}
      />
    </div>
  )
}

function AnswerFields({ value, onChange }: FieldsProps<QuerySettings>) {
  const set = (change: Partial<QuerySettings>) => onChange({ ...value, ...change })
  return (
    <div className="divide-y">
      <SelectRow
        label="Page references"
        hint="How an answer shows the pages it is based on."
        value={value.citation_style}
        onChange={(citation_style) => set({ citation_style })}
        options={[
          { value: 'inline', label: 'In the text (pages 4-6)' },
          { value: 'footnote', label: 'Footnotes [1], [2]' },
          { value: 'none', label: 'None' },
        ]}
      />
      <SliderRow
        label="Keep answers for"
        hint="Repeating a question within this time is free."
        value={value.cache_ttl_hours}
        onChange={(cache_ttl_hours) => set({ cache_ttl_hours })}
        min={1}
        max={168}
        format={(hours) => `${hours} h`}
      />
    </div>
  )
}

function ModelFields({ value, onChange }: FieldsProps<ModelConfig>) {
  const set = (change: Partial<ModelConfig>) => onChange({ ...value, ...change })
  return (
    <div className="divide-y">
      <SelectRow
        label="Model"
        hint="Finds the right sections and writes the answers."
        value={value.model}
        onChange={(model) => set({ model })}
        options={[
          { value: 'gpt-4o', label: 'GPT-4o (recommended)' },
          { value: 'gpt5', label: 'GPT-5' },
          { value: 'gpt5-mini', label: 'GPT-5 Mini' },
          { value: 'gpt5-nano', label: 'GPT-5 Nano' },
        ]}
      />
      <SliderRow
        label="Temperature"
        hint="Low values stay close to the document. High values vary more."
        value={value.temperature}
        onChange={(temperature) => set({ temperature })}
        min={0}
        max={2}
        step={0.1}
        format={(temperature) => temperature.toFixed(1)}
      />
      <SliderRow
        label="Longest answer"
        hint="In tokens. Longer answers cost more."
        value={value.max_tokens}
        onChange={(max_tokens) => set({ max_tokens })}
        min={100}
        max={16000}
        step={100}
      />
    </div>
  )
}
