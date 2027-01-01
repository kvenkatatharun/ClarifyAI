const API_BASE_URL = (
  import.meta.env.VITE_API_URL ||
  (import.meta.env.DEV ? 'http://localhost:5000' : '')
).replace(/\/+$/, '')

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

function uploadRequest(path, { method = 'POST', body, token, onProgress } = {}) {
  if (typeof onProgress !== 'function') {
    return request(path, { method, body, token, isFormData: true })
  }
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open(method, `${API_BASE_URL}${path}`, true)
    xhr.setRequestHeader('Accept', 'application/json')
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    }
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && evt.total > 0) {
        onProgress(Math.min(99, Math.round((evt.loaded / evt.total) * 100)))
      }
    }
    xhr.onload = () => {
      let data
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : {}
      } catch {
        data = {}
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(100)
        resolve(data)
      } else {
        reject(
          new ApiError(
            data.error || 'Something went wrong. Please try again.',
            xhr.status || 0,
            data,
          ),
        )
      }
    }
    xhr.onerror = () => {
      reject(
        new ApiError(
          'Unable to reach the ClarifyAI server. Please verify the backend is running.',
          0,
          { networkError: true },
        ),
      )
    }
    xhr.onabort = () => {
      reject(new ApiError('Upload cancelled.', 0, { aborted: true }))
    }
    xhr.send(body)
  })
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
  uploadDeveloperAvatar: (token, file, onProgress) => {
    const formData = new FormData()
    formData.append('avatar', file)
    return uploadRequest('/api/developer/profile/avatar', {
      method: 'POST',
      body: formData,
      token,
      onProgress,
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
  developerUpdateProjectStatus: (token, projectId, payload) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/developer-status`, {
      method: 'POST',
      body: payload,
      token,
    }),
  getProjectAssignedDeveloper: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/assigned-developer`, {
      method: 'GET',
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
  listProjectDocuments: (token, projectId, params) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/documents${toQueryString(params)}`, {
      method: 'GET',
      token,
    }),
  uploadProjectDocument: (
    token,
    projectId,
    file,
    category = 'GENERAL',
    description = '',
    onProgress,
  ) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('category', category)
    formData.append('description', description)
    return uploadRequest(`/api/projects/${encodeURIComponent(projectId)}/documents`, {
      method: 'POST',
      body: formData,
      token,
      onProgress,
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
  answerClarification: (
    token,
    projectId,
    clarificationId,
    { answer_text, file, document_id },
    onProgress,
  ) => {
    if (file) {
      const formData = new FormData()
      formData.append('answer_text', answer_text)
      formData.append('document', file)
      return uploadRequest(
        `/api/projects/${encodeURIComponent(projectId)}/clarifications/${encodeURIComponent(clarificationId)}/answer`,
        {
          method: 'POST',
          body: formData,
          token,
          onProgress,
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
  sendMessage: (token, projectId, { body, file }, onProgress) => {
    if (file) {
      const formData = new FormData()
      formData.append('body', body || '')
      formData.append('attachment', file)
      return uploadRequest(`/api/projects/${encodeURIComponent(projectId)}/messages`, {
        method: 'POST',
        body: formData,
        token,
        onProgress,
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
  getProjectAiStatus: (token, projectId, { poll = false } = {}) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/ai/status${poll ? '?poll=1' : ''}`, {
      method: 'GET',
      token,
    }),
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

  // Email Services & Account Recovery
  getEmailSettings: (token) =>
    request('/api/account/email-settings', { method: 'GET', token }),
  initiatePrimaryEmailChange: (token, payload) =>
    request('/api/account/email-settings/primary/initiate', {
      method: 'POST',
      body: payload,
      token,
    }),
  verifyPrimaryEmailChange: (token, payload) =>
    request('/api/account/email-settings/primary/verify', {
      method: 'POST',
      body: payload,
      token,
    }),
  resendPrimaryEmailOtp: (token, payload) =>
    request('/api/account/email-settings/primary/resend', {
      method: 'POST',
      body: payload,
      token,
    }),
  cancelPrimaryEmailChange: (token) =>
    request('/api/account/email-settings/primary/cancel', {
      method: 'POST',
      token,
    }),
  initiateBackupEmail: (token, payload) =>
    request('/api/account/email-settings/backup/initiate', {
      method: 'POST',
      body: payload,
      token,
    }),
  verifyBackupEmail: (token, payload) =>
    request('/api/account/email-settings/backup/verify', {
      method: 'POST',
      body: payload,
      token,
    }),
  resendBackupEmailOtp: (token, payload) =>
    request('/api/account/email-settings/backup/resend', {
      method: 'POST',
      body: payload,
      token,
    }),
  removeBackupEmail: (token, payload) =>
    request('/api/account/email-settings/backup/remove', {
      method: 'POST',
      body: payload,
      token,
    }),
  initiateAccountRecovery: (payload) =>
    request('/api/account/recovery/initiate', {
      method: 'POST',
      body: payload,
    }),
  resendRecoveryBackupOtp: (payload) =>
    request('/api/account/recovery/resend-backup-otp', {
      method: 'POST',
      body: payload,
    }),
  verifyRecoveryBackupOtp: (payload) =>
    request('/api/account/recovery/verify-backup-otp', {
      method: 'POST',
      body: payload,
    }),
  initiateRecoveryNewPrimary: (payload) =>
    request('/api/account/recovery/new-email/initiate', {
      method: 'POST',
      body: payload,
    }),
  resendRecoveryNewPrimaryOtp: (payload) =>
    request('/api/account/recovery/new-email/resend', {
      method: 'POST',
      body: payload,
    }),
  verifyRecoveryNewPrimary: (payload) =>
    request('/api/account/recovery/new-email/verify', {
      method: 'POST',
      body: payload,
    }),

  // Phase 8: In-Dashboard Password Management, Notification & Privacy Preferences
  changeDashboardPassword: (token, payload) =>
    request('/api/account/password/change', {
      method: 'POST',
      body: payload,
      token,
    }),
  forgotDashboardPassword: (token) =>
    request('/api/account/password/forgot', {
      method: 'POST',
      body: {},
      token,
    }),
  getAccountPreferences: (token) =>
    request('/api/account/preferences', {
      method: 'GET',
      token,
    }),
  saveNotificationPreferences: (token, payload) =>
    request('/api/account/preferences/notifications', {
      method: 'PUT',
      body: payload,
      token,
    }),
  savePrivacyPreferences: (token, payload) =>
    request('/api/account/preferences/privacy', {
      method: 'PUT',
      body: payload,
      token,
    }),

  // Phase 9: Client Profile Enhancement, Shared Username Update & Developer Updates
  getClientProfile: (token) =>
    request('/api/client/profile', { method: 'GET', token }),
  updateClientProfile: (token, payload) =>
    request('/api/client/profile', {
      method: 'PUT',
      body: payload,
      token,
    }),
  updateAccountUsername: (token, username) =>
    request('/api/account/username', {
      method: 'PUT',
      body: { username },
      token,
    }),
  getProjectClientProfile: (token, projectId) =>
    request(`/api/projects/${encodeURIComponent(projectId)}/client-profile`, {
      method: 'GET',
      token,
    }),
}
