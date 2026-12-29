const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:5000').replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message, status, data = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

async function request(path, { method = 'GET', body, token, isFormData = false } = {}) {
  const headers = {
    Accept: 'application/json',
  }

  if (body !== undefined && !isFormData) {
    headers['Content-Type'] = 'application/json'
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body:
        body === undefined
          ? undefined
          : isFormData
            ? body
            : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(
      'Unable to reach the ClarifyAI server. Please verify the backend is running.',
      0,
      { networkError: true },
    )
  }

  let data
  try {
    data = await response.json()
  } catch {
    data = {}
  }

  if (!response.ok) {
    throw new ApiError(
      data.error || 'Something went wrong. Please try again.',
      response.status,
      data,
    )
  }

  return data
}

function toQueryString(params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && String(val).trim() !== '') {
      search.set(key, String(val).trim())
    }
  })
  const qs = search.toString()
  return qs ? `?${qs}` : ''
}

export const authApi = {
  register: (payload) => request('/api/auth/register', { method: 'POST', body: payload }),
  login: (payload) => request('/api/auth/login', { method: 'POST', body: payload }),
  verifyOtp: (payload) => request('/api/auth/verify-otp', { method: 'POST', body: payload }),
  resendOtp: (payload) => request('/api/auth/resend-otp', { method: 'POST', body: payload }),
  forgotPassword: (payload) =>
    request('/api/auth/forgot-password', { method: 'POST', body: payload }),
  resetPassword: (payload) =>
    request('/api/auth/reset-password', { method: 'POST', body: payload }),
  logout: (token) => request('/api/auth/logout', { method: 'POST', token }),
  me: (token) => request('/api/auth/me', { method: 'GET', token }),
  dashboard: (token) => request('/api/dashboard', { method: 'GET', token }),
  clientDashboard: (token) => request('/api/client/dashboard', { method: 'GET', token }),
  developerDashboard: (token) => request('/api/developer/dashboard', { method: 'GET', token }),

  // Phase 2: Developer Profile & Public Directory
  getDeveloperProfile: (token) => request('/api/developer/profile', { method: 'GET', token }),
  updateDeveloperProfile: (token, payload) =>
    request('/api/developer/profile', { method: 'PUT', body: payload, token }),
  updateDeveloperVisibility: (token, payload) =>
    request('/api/developer/profile/visibility', { method: 'PUT', body: payload, token }),
  uploadDeveloperAvatar: (token, file) => {
    const formData = new FormData()
    formData.append('avatar', file)
    return request('/api/developer/profile/avatar', {
      method: 'POST',
      body: formData,
      token,
      isFormData: true,
    })
  },
  deleteDeveloperAvatar: (token) =>
    request('/api/developer/profile/avatar', { method: 'DELETE', token }),
  findDevelopers: (token, params) =>
    request(`/api/developers${toQueryString(params)}`, { method: 'GET', token }),
  getPublicDeveloper: (token, username) =>
    request(`/api/developers/${encodeURIComponent(username)}`, { method: 'GET', token }),

  // Phase 3: Projects, Invitations & Completion Workflow
  listProjects: (token, params) =>
    request(`/api/projects${toQueryString(params)}`, { method: 'GET', token }),
  createProject: (token, payload) =>
    request('/api/projects', { method: 'POST', body: payload, token }),
  updateProject: (token, projectId, payload) =>
    request(`/api/projects/${encodeURIComponent(projectId)}`, {
      method: 'PATCH',
      body: payload,
      token,
    }),
  cancelProject: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/cancel`, {
      method: 'POST',
      token,
    }),
  requestProjectCompletion: (token, projectId, payload = {}) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/request-completion`, {
      method: 'POST',
      body: payload,
      token,
    }),
  approveProjectCompletion: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/approve-completion`, {
      method: 'POST',
      token,
    }),
  inviteDeveloper: (token, projectId, payload) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/invite`, {
      method: 'POST',
      body: payload,
      token,
    }),
  listInvitations: (token, params) =>
    request(`/api/invitations${toQueryString(params)}`, { method: 'GET', token }),
  acceptInvitation: (token, invitationId) =>
    request(`/api/invitations/${encodeURIComponent(invitationId)}/accept`, {
      method: 'POST',
      token,
    }),
  declineInvitation: (token, invitationId) =>
    request(`/api/invitations/${encodeURIComponent(invitationId)}/decline`, {
      method: 'POST',
      token,
    }),

  // Phase 4: Shared Workspace, Documents, Clarifications, Chat, Briefs & Notifications
  getProjectWorkspace: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/workspace`, { method: 'GET', token }),
  listProjectDocuments: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/documents`, { method: 'GET', token }),
  uploadProjectDocument: (token, projectId, file, category = 'GENERAL', description = '') => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('category', category)
    formData.append('description', description)
    return request(`/api/projects/${encodeURIComponent(projectId)}/documents`, {
      method: 'POST',
      body: formData,
      token,
      isFormData: true,
    })
  },
  getDocumentDownload: (token, projectId, docId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}/download`,
      { method: 'GET', token },
    ),
  listClarifications: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/clarifications`, {
      method: 'GET',
      token,
    }),
  createClarification: (token, projectId, payload) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/clarifications`, {
      method: 'POST',
      body: payload,
      token,
    }),
  answerClarification: (token, projectId, clarificationId, { answer_text, file, document_id }) => {
    if (file) {
      const formData = new FormData()
      formData.append('answer_text', answer_text)
      formData.append('document', file)
      return request(
        `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(clarificationId)}/answer`,
        {
          method: 'POST',
          body: formData,
          token,
          isFormData: true,
        },
      )
    }
    return request(
      `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(clarificationId)}/answer`,
      {
        method: 'POST',
        body: { answer_text, document_id },
        token,
      },
    )
  },
  resolveClarification: (token, projectId, clarificationId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(clarificationId)}/resolve`,
      { method: 'POST', token },
    ),
  listMessages: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/messages`, {
      method: 'GET',
      token,
    }),
  sendMessage: (token, projectId, { body, file }) => {
    if (file) {
      const formData = new FormData()
      formData.append('body', body || '')
      formData.append('attachment', file)
      return request(`/api/projects/${encodeURIComponent(projectId)}/messages`, {
        method: 'POST',
        body: formData,
        token,
        isFormData: true,
      })
    }
    return request(`/api/projects/${encodeURIComponent(projectId)}/messages`, {
      method: 'POST',
      body: { body },
      token,
    })
  },
  getProjectBriefs: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/briefs`, {
      method: 'GET',
      token,
    }),
  listNotifications: (token) => request('/api/notifications', { method: 'GET', token }),
  markNotificationRead: (token, notificationId) =>
    request(`/api/notifications/${encodeURIComponent(notificationId)}/read`, {
      method: 'POST',
      token,
    }),
  markAllNotificationsRead: (token) =>
    request('/api/notifications/read-all', { method: 'POST', token }),

  // Phase 5: Real AI Analysis, Draft Review, Approval, PDF & Final Brief Confirmation
  getProjectAiStatus: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/ai/status`, { method: 'GET', token }),
  startProjectAiAnalysis: (token, projectId, runMode = 'INITIAL_ANALYSIS') =>
    request(`/api/projects/${encodeURIComponent(projectId)}/ai/analyze`, {
      method: 'POST',
      body: { run_mode: runMode },
      token,
    }),
  retryAiRun: (token, projectId, runId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/runs/${encodeURIComponent(runId)}/retry`,
      { method: 'POST', token },
    ),
  editAiReport: (token, projectId, reportId, payload) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/reports/${encodeURIComponent(reportId)}`,
      { method: 'PATCH', body: payload, token },
    ),
  sendAiQuestions: (token, projectId, reportId, questions) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/reports/${encodeURIComponent(reportId)}/send-questions`,
      { method: 'POST', body: { questions }, token },
    ),
  approveAiReport: (token, projectId, reportId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/reports/${encodeURIComponent(reportId)}/approve`,
      { method: 'POST', token },
    ),
  sendAiReportToClient: (token, projectId, reportId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/reports/${encodeURIComponent(reportId)}/send-to-client`,
      { method: 'POST', token },
    ),
  downloadAiReportPdf: (token, projectId, reportId) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/ai/reports/${encodeURIComponent(reportId)}/pdf`,
      { method: 'GET', token },
    ),
  confirmBriefVersion: (token, projectId, versionId, acceptedSuggestions = []) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/briefs/versions/${encodeURIComponent(versionId)}/confirm`,
      { method: 'POST', body: { accepted_suggestions: acceptedSuggestions }, token },
    ),
  requestBriefChanges: (token, projectId, versionId, note) =>
    request(
      `/api/projects/${encodeURIComponent(projectId)}/briefs/versions/${encodeURIComponent(versionId)}/request-changes`,
      { method: 'POST', body: { note }, token },
    ),
}
