import axios from 'axios'

class ApiClient {
  constructor() {
    this.client = axios.create({
      baseURL: '/api',
      headers: {
        'Content-Type': 'application/json'
      }
    })
    
    this.apiKey = null
  }

  setApiKey(key) {
    this.apiKey = key
    if (key) {
      this.client.defaults.headers.common['X-API-Key'] = key
    } else {
      delete this.client.defaults.headers.common['X-API-Key']
    }
  }

  async getCurrentUsage() {
    try {
      const response = await this.client.get('/analytics/current')
      return response.data
    } catch (error) {
      if (error.response?.status === 404) {
        console.warn('Analytics endpoint not found - feature may not be available')
      }
      throw error
    }
  }

  async getQuotaStatus() {
    try {
      const response = await this.client.get('/analytics/quota')
      return response.data
    } catch (error) {
      if (error.response?.status === 404) {
        console.warn('Quota endpoint not found - feature may not be available')
      }
      throw error
    }
  }

  async getEndpointBreakdown(days = 7) {
    try {
      const response = await this.client.get('/analytics/endpoints', {
        params: { days }
      })
      return response.data
    } catch (error) {
      if (error.response?.status === 404) {
        console.warn('Endpoints breakdown not found - feature may not be available')
      }
      throw error
    }
  }

  async getUsageTrends(granularity = 'daily', days = 7) {
    const response = await this.client.get('/analytics/trends', {
      params: { granularity, days }
    })
    return response.data
  }

  async createApiKey(userId, tierId) {
    const response = await this.client.post('/v1/keys', {
      userId,
      tierId
    })
    return response.data
  }

  async listApiKeys(userId) {
    const response = await this.client.get('/v1/keys', {
      params: { userId }
    })
    return response.data
  }

  async revokeApiKey(keyId) {
    const response = await this.client.delete(`/v1/keys/${keyId}`)
    return response.data
  }

  async checkHealth() {
    const response = await axios.get('/health')
    return response.data
  }
}

const api = new ApiClient()
export default api
