/**
 * API Client for Service_RAG Backend
 * Communicates with API Gateway at port 8000
 */

import axios from 'axios'

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120000, // 2 minutes for long operations
  withCredentials: true, // send the login cookie
  headers: {
    'Content-Type': 'application/json',
  },
})

// ============================================================================
// Auth API
// ============================================================================

/** Window event fired when the server no longer accepts the login */
export const AUTH_EXPIRED = 'auth:expired'

export interface User {
  id: number
  username: string
  is_admin: boolean // may change the settings everyone shares, such as the model
  has_security_question: boolean
}

export interface AuthStatus {
  has_accounts: boolean
  needs_signup_code: boolean
  user: User | null
}

export interface SignUpCheck {
  username_taken: boolean
  easy_to_guess?: boolean // unknown while the password is too short
}

interface SecurityQuestion {
  question: string
  answer: string
}

export const authApi = {
  /**
   * Who is logged in, and whether anyone has signed up yet
   */
  getStatus: async (): Promise<AuthStatus> => {
    const response = await api.get<AuthStatus>('/api/auth/status')
    return response.data
  },

  signUp: async (form: SecurityQuestion & { username: string; password: string; code: string }): Promise<User> => {
    const response = await api.post<User>('/api/auth/signup', form)
    return response.data
  },

  /**
   * What to tell someone who is still typing. Signing up checks both again.
   */
  checkSignUp: async (username: string, password: string): Promise<SignUpCheck> => {
    const response = await api.post<SignUpCheck>('/api/auth/check', { username, password })
    return response.data
  },

  login: async (username: string, password: string): Promise<User> => {
    const response = await api.post<User>('/api/auth/login', { username, password })
    return response.data
  },

  /**
   * Forgotten password, step 1: the question to answer
   */
  getSecurityQuestion: async (username: string): Promise<string> => {
    const response = await api.post<{ question: string }>('/api/auth/forgot-password', { username })
    return response.data.question
  },

  /**
   * Forgotten password, step 2: set a new one and log in
   */
  resetPassword: async (form: { username: string; answer: string; password: string }): Promise<User> => {
    const response = await api.post<User>('/api/auth/reset-password', form)
    return response.data
  },

  changePassword: async (currentPassword: string, newPassword: string): Promise<void> => {
    await api.post('/api/auth/change-password', { current_password: currentPassword, new_password: newPassword })
  },

  /**
   * Replacing a question needs the current password. Choosing the first one does not.
   */
  setSecurityQuestion: async (form: SecurityQuestion & { password?: string }): Promise<void> => {
    await api.post('/api/auth/security-question', form)
  },

  logout: async (): Promise<void> => {
    await api.post('/api/auth/logout')
  },
}

// ============================================================================
// Documents API
// ============================================================================

export interface Document {
  id: number
  filename: string
  file_path: string
  created_at: string  // API returns created_at not upload_date
  size: number  // API returns size not file_size
  page_count?: number  // API returns page_count not num_pages
  status: 'uploaded' | 'processing' | 'indexed' | 'error'
  tree_id: number | null
}

/** Lines of a page, each as x, y, width and height in fractions of the page */
export interface Passage {
  page: number
  marks: [number, number, number, number][]
  is_best: boolean
}

export const documentsApi = {
  /**
   * The address of a page's image. The date tells apart documents that got the same ID on a server that lost its data.
   */
  pageImage: ({ id, created_at }: Document, page: number, width: number): string =>
    api.getUri({ url: `/api/documents/${id}/pages/${page}/image`, params: { width, v: created_at } }),

  /**
   * The address of the PDF, opened at a page
   */
  file: ({ id }: Document, page: number): string => `${api.getUri({ url: `/api/documents/${id}/file` })}#page=${page}`,

  /**
   * The lines on these pages that are closest to a text
   */
  findPassages: async (id: number, search: { text: string; start: number; end: number }): Promise<Passage[]> => {
    const response = await api.post<{ passages: Passage[] }>(`/api/documents/${id}/passages`, search)
    return response.data.passages
  },

  /**
   * Upload a PDF document. onProgress gets the sent part as a percentage.
   */
  upload: async (file: File, onProgress: (percent: number) => void): Promise<Document> => {
    const formData = new FormData()
    formData.append('file', file)

    const response = await api.post<Document>('/api/documents/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 600000, // 10 minutes, for large files on slow connections
      onUploadProgress: ({ progress = 0 }) => onProgress(Math.round(progress * 100)),
    })

    return response.data
  },

  /**
   * Get all documents
   */
  getAll: async (): Promise<Document[]> => {
    const response = await api.get<{ documents: Document[] }>('/api/documents')
    return response.data.documents
  },

  /**
   * Get a single document by ID
   */
  getById: async (id: number): Promise<Document> => {
    const response = await api.get<Document>(`/api/documents/${id}`)
    return response.data
  },

  /**
   * Delete a document
   */
  delete: async (id: number): Promise<void> => {
    await api.delete(`/api/documents/${id}`)
  },
}

// ============================================================================
// Google Drive API
// ============================================================================

/** From the Google Cloud project. Google accepts both only from this site. */
export interface DriveConfig {
  client_id: string
  api_key: string
}

export const driveApi = {
  /**
   * Get what Google's file picker needs, or null if it is not set up
   */
  getConfig: async (): Promise<DriveConfig | null> => {
    const response = await api.get<DriveConfig | null>('/api/drive/config')
    return response.data
  },
}

// ============================================================================
// Tree API
// ============================================================================

export interface TreeNode {
  title: string
  start_index: number
  end_index: number
  node_id?: string
  nodes?: TreeNode[]
  text?: string
  summary?: string
}

export interface Tree {
  id: number
  doc_id: number
  tree_data: TreeNode[]
  num_pages: number
  num_nodes: number
  created_at: string
}

/** An entry in a document's table of contents */
export interface Section {
  id: string
  title: string
  start: number
  end: number
  summary?: string
  sections: Section[]
}

/** Section IDs can be switched off in the settings, so a section without one gets its position */
const toSections = (nodes: TreeNode[], parent = ''): Section[] => nodes.map((node, index) => {
  const id = node.node_id ?? `${parent}${index}.`
  return {
    id,
    title: node.title,
    start: node.start_index,
    end: node.end_index,
    summary: node.summary,
    sections: toSections(node.nodes ?? [], id),
  }
})

export const treeApi = {
  /**
   * Generate tree for a document
   */
  generate: async (docId: number): Promise<{ tree_id: number; status: string; message: string }> => {
    const response = await api.post(`/api/trees/generate/${docId}`, {}, {
      timeout: 300000, // 5 minutes for tree generation
    })
    return response.data
  },

  /**
   * Get tree for a document
   */
  getByDocId: async (docId: number): Promise<Tree> => {
    const response = await api.get<Tree>(`/api/trees/document/${docId}`)
    return response.data
  },

  /**
   * Get tree by ID
   */
  getById: async (treeId: number): Promise<Tree> => {
    const response = await api.get<Tree>(`/api/trees/${treeId}`)
    return response.data
  },

  /**
   * Get a document's table of contents
   */
  getOutline: async (docId: number): Promise<Section[]> => {
    const response = await api.get<Tree>(`/api/trees/document/${docId}`, { params: { outline: true } })
    return toSections(response.data.tree_data)
  },
}

// ============================================================================
// Settings API
// ============================================================================

export interface TreeSettings {
  toc_check_page_num: number
  max_page_num_each_node: number
  max_token_num_each_node: number
  max_tree_depth: number
  max_retry: number
  if_add_node_id: boolean
  if_add_node_summary: boolean
}

export interface QuerySettings {
  citation_style: 'inline' | 'footnote' | 'none'
  cache_ttl_hours: number
}

export interface ModelConfig {
  model: 'gpt-4o' | 'gpt5' | 'gpt5-mini' | 'gpt5-nano'
  temperature: number
  max_tokens: number
}

export const settingsApi = {
  /**
   * Get tree generation settings
   */
  getTreeSettings: async (): Promise<TreeSettings> => {
    const response = await api.get<TreeSettings>('/api/settings/tree')
    return response.data
  },

  /**
   * Update tree generation settings
   */
  updateTreeSettings: async (settings: Partial<TreeSettings>): Promise<TreeSettings> => {
    const response = await api.post<TreeSettings>('/api/settings/tree', settings)
    return response.data
  },

  /**
   * Get query settings
   */
  getQuerySettings: async (): Promise<QuerySettings> => {
    const response = await api.get<QuerySettings>('/api/settings/query')
    return response.data
  },

  /**
   * Update query settings
   */
  updateQuerySettings: async (settings: Partial<QuerySettings>): Promise<QuerySettings> => {
    const response = await api.post<QuerySettings>('/api/settings/query', settings)
    return response.data
  },

  /**
   * Get model configuration
   */
  getModelConfig: async (): Promise<ModelConfig> => {
    const response = await api.get<ModelConfig>('/api/settings/model')
    return response.data
  },

  /**
   * Update model configuration
   */
  updateModelConfig: async (config: Partial<ModelConfig>): Promise<ModelConfig> => {
    const response = await api.post<ModelConfig>('/api/settings/model', config)
    return response.data
  },
}

// ============================================================================
// Query API (PageIndex Two-Stage Retrieval)
// ============================================================================

export interface Citation {
  node_id: string
  section: string
  start_page: number
  end_page: number
}

export interface QueryRequest {
  question: string
  document_id: number
  use_cache?: boolean
  include_citations?: boolean
}

export interface QueryResponse {
  question: string
  answer: string
  citations: Citation[]
  tokens_used: number
  cost: number
  cached: boolean
  relevant_nodes: string[]
}

export const queryApi = {
  /**
   * Query a document using PageIndex two-stage retrieval
   */
  query: async (request: QueryRequest): Promise<QueryResponse> => {
    const response = await api.post<QueryResponse>('/api/query', request, {
      timeout: 180000, // 3 minutes for query processing
    })
    return response.data
  },
}

// ============================================================================
// Conversations API
// ============================================================================

export interface Message {
  id: number
  role: 'user' | 'assistant'
  content: string
  tokens: number | null
  cost: number | null
  metadata: { citations: Citation[]; cached: boolean; relevant_nodes: string[] } | null
  created_at: string
}

export interface Conversation {
  id: number
  title: string
  doc_id: number | null
  created_at: string
  updated_at: string
}

export const conversationsApi = {
  /**
   * Get all conversations that have messages, latest first
   */
  getAll: async (): Promise<Conversation[]> => {
    const response = await api.get<{ conversations: Conversation[] }>('/api/conversations')
    return response.data.conversations
  },

  /**
   * Get a single conversation with messages
   */
  getById: async (id: number): Promise<Conversation & { messages: Message[] }> => {
    const response = await api.get<Conversation & { messages: Message[] }>(`/api/conversations/${id}`)
    return response.data
  },

  /**
   * Create a new conversation
   */
  create: async (title: string, docId: number): Promise<Conversation> => {
    const response = await api.post<Conversation>('/api/conversations', { title, doc_id: docId })
    return response.data
  },

  /**
   * Delete a conversation
   */
  delete: async (id: number): Promise<void> => {
    await api.delete(`/api/conversations/${id}`)
  },
}

// ============================================================================
// Stats API
// ============================================================================

export interface Stats {
  total_documents: number
  total_trees: number
  total_conversations: number
  cache_stats: {
    size: number
    hit_rate: number
  }
}

export const statsApi = {
  getAll: async (): Promise<Stats> => {
    const response = await api.get<Stats>('/api/stats')
    return response.data
  },
}

// ============================================================================
// Error Handling
// ============================================================================

// Add response interceptor for error handling
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response) {
      // Server responded with error
      const message = error.response.data?.detail || error.response.data?.message || error.message
      console.error('API Error:', message)
      if (error.response.status === 401 && error.config?.url !== '/api/auth/login') {
        window.dispatchEvent(new Event(AUTH_EXPIRED))
      }
      throw new Error(message)
    } else if (error.request) {
      // Request made but no response
      console.error('Network Error:', error.message)
      throw new Error('Network error: Unable to reach the server')
    } else {
      // Something else happened
      console.error('Error:', error.message)
      throw error
    }
  }
)

export default api
