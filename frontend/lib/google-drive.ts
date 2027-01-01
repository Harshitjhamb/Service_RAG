/**
 * Choosing PDFs from Google Drive. The browser gets them straight from Google, and the app
 * sees only the files that were chosen. The access lasts until they are copied and is not stored.
 */

import axios from 'axios'
import type { DriveConfig } from '@/lib/api'
import { withoutPdf } from '@/lib/utils'

// Google's scripts come without types
declare const gapi: any
declare const google: any

const SCRIPTS = ['https://apis.google.com/js/api.js', 'https://accounts.google.com/gsi/client']
const SCOPE = 'https://www.googleapis.com/auth/drive.file' // only files chosen in the picker

export interface DrivePdf {
  name: string
  size: number // 0 if Google does not say
  download: (onProgress: (percent: number) => void) => Promise<File>
}

const addScript = (src: string) => new Promise((resolve, reject) => {
  const script = document.createElement('script')
  script.src = src
  script.onload = resolve
  script.onerror = reject
  document.head.append(script)
})

let loading: Promise<unknown> | null = null

/** Call this before the picker is needed, because browsers only open a window right after a click */
export function loadPicker(): Promise<unknown> {
  loading ??= Promise.all(SCRIPTS.map(addScript))
    .then(() => new Promise((callback, onerror) => gapi.load('picker', { callback, onerror })))
    .catch(() => {
      loading = null
      throw new Error('Google Drive could not be reached. An ad blocker can cause this.')
    })
  return loading
}

/** Opens Google's window to log in and allow access. Null if the user closes it. */
const askForAccess = (clientId: string) => new Promise<string | null>((resolve, reject) => {
  google.accounts.oauth2.initTokenClient({
    client_id: clientId,
    scope: SCOPE,
    prompt: '', // asks only the first time
    callback: ({ access_token }: { access_token?: string }) => resolve(access_token ?? null),
    error_callback: ({ type }: { type: string }) => (
      type === 'popup_failed_to_open'
        ? reject(new Error('Your browser blocked the Google window. Allow pop-ups for this site and try again.'))
        : resolve(null)
    ),
  }).requestAccessToken()
})

interface PickerResponse {
  action: string
  docs: { id: string; name: string; sizeBytes?: number }[]
}

/** Lets the user choose PDFs. Empty if they change their mind. */
export async function pickPdfs({ client_id, api_key }: DriveConfig): Promise<DrivePdf[]> {
  await loadPicker()
  const token = await askForAccess(client_id)
  if (!token) return []

  const { picker } = google
  const view = new picker.DocsView(picker.ViewId.DOCS)
    .setMimeTypes('application/pdf')
    .setIncludeFolders(true)
    .setMode(picker.DocsViewMode.LIST)
  const chosen = await new Promise<PickerResponse['docs']>((resolve, reject) => {
    new picker.PickerBuilder()
      .addView(view)
      .enableFeature(picker.Feature.MULTISELECT_ENABLED)
      .setAppId(client_id.split('-')[0]) // a client ID starts with the number of its project
      .setDeveloperKey(api_key)
      .setOAuthToken(token)
      .setCallback(({ action, docs }: PickerResponse) => {
        if (action === picker.Action.PICKED) resolve(docs)
        else if (action === picker.Action.CANCEL) resolve([])
        else if (action === picker.Action.ERROR) reject(new Error('Google Drive could not be opened.'))
      })
      .build()
      .setVisible(true)
  })
  return chosen.map(({ id, name, sizeBytes: size = 0 }) => ({
    name,
    size,
    download: (onProgress) => download(id, name, size, token, onProgress),
  }))
}

async function download(id: string, name: string, size: number, token: string, onProgress: (percent: number) => void) {
  try {
    const { data } = await axios.get<Blob>(`https://www.googleapis.com/drive/v3/files/${id}`, {
      params: { alt: 'media', supportsAllDrives: true },
      headers: { Authorization: `Bearer ${token}` },
      responseType: 'blob',
      onDownloadProgress: ({ loaded }) => size && onProgress(Math.min(100, Math.round((loaded / size) * 100))),
    })
    return new File([data], `${withoutPdf(name)}.pdf`, { type: 'application/pdf' })
  } catch {
    throw new Error('Google Drive did not send it.')
  }
}
