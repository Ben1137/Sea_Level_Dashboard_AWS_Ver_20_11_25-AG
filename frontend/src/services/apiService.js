import { API_BASE_URL } from '../config';
/**
 * API Service with proper error handling and request management
 */

class ApiError extends Error {
  constructor(status, statusText, data = null) {
    super(`HTTP ${status}: ${statusText}`);
    this.status = status;
    this.statusText = statusText;
    this.data = data;
    this.name = 'ApiError';
  }
}

class ApiService {
  constructor(baseURL = API_BASE_URL) {
    this.baseURL = baseURL;
    this.timeout = 60000; // Increased to 60 seconds
    this.activeRequests = new Map();
    this.cache = new Map();
    this.cacheTimeout = 5 * 60 * 1000; // 5 minutes
    this.retryAttempts = 2; // Reduced retries to avoid long delays
    this.retryDelay = 2000; // Increased delay between retries
  }

  // Cache management
  getCacheKey(endpoint, params = {}) {
    return `${endpoint}_${JSON.stringify(params)}`;
  }

  getFromCache(key) {
    const cached = this.cache.get(key);
    if (cached && Date.now() - cached.timestamp < this.cacheTimeout) {
      return cached.data;
    }
    this.cache.delete(key);
    return null;
  }

  setCache(key, data) {
    this.cache.set(key, {
      data,
      timestamp: Date.now()
    });
    // Cleanup old cache entries
    if (this.cache.size > 100) {
      const firstKey = this.cache.keys().next().value;
      this.cache.delete(firstKey);
    }
  }

  async request(endpoint, options = {}) {
    const requestId = `${options.method || 'GET'}_${endpoint}`;
    
    // Check cache for GET requests
    if (!options.method || options.method === 'GET') {
      const cacheKey = this.getCacheKey(endpoint, options.params);
      const cachedData = this.getFromCache(cacheKey);
      if (cachedData) {
        return cachedData;
      }
    }
    
    // Cancel previous request if exists (but allow multiple concurrent requests)
    // if (this.activeRequests.has(requestId)) {
    //   this.activeRequests.get(requestId).abort();
    // }

    const method = (options.method || 'GET').toUpperCase();
    // Never retry writes: a lost response must not apply a calibration twice.
    const attempts = method === 'GET' ? this.retryAttempts : 1;

    let lastError;
    for (let attempt = 0; attempt < attempts; attempt++) {
      const controller = new AbortController();
      this.activeRequests.set(requestId, controller);
      try {
        const timeoutId = setTimeout(() => controller.abort(), this.timeout);
        
        const response = await fetch(`${this.baseURL}${endpoint}`, {
          ...options,
          signal: controller.signal,
          headers: {
            'Content-Type': 'application/json',
            ...options.headers
          }
        });

        clearTimeout(timeoutId);
        
        if (!response.ok) {
          let errorData = null;
          try {
            errorData = await response.json();
          } catch {
            // Ignore JSON parsing errors for error responses
          }
          throw new ApiError(response.status, response.statusText, errorData);
        }

        const data = await response.json();
        
        // Cache successful GET requests
        if (!options.method || options.method === 'GET') {
          const cacheKey = this.getCacheKey(endpoint, options.params);
          this.setCache(cacheKey, data);
        }
        
        this.activeRequests.delete(requestId);
        return data;
        
      } catch (error) {
        lastError = error;
        
        if (error.name === 'AbortError') {
          this.activeRequests.delete(requestId);
          throw new Error('Request cancelled');
        }
        
        // Don't retry on client errors (4xx) - especially 404 for missing data
        if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
          this.activeRequests.delete(requestId);
          // For 404 errors, return empty array instead of throwing to prevent infinite retries
          if (error.status === 404 && (endpoint.includes('/api/data') || endpoint.includes('station='))) {
            console.warn(`No data available for request: ${endpoint}`);
            return [];
          }
          throw error;
        }
        
        // Wait before retry
        if (attempt < attempts - 1) {
          await new Promise(resolve => setTimeout(resolve, this.retryDelay * (attempt + 1)));
        }
      }
    }
    
    this.activeRequests.delete(requestId);
    throw lastError;
  }

  async getStations() {
    try {
      const data = await this.request('/api/stations');
      return {
        stations: Array.isArray(data.stations) ? data.stations : [],
        database_available: data.database_available || false
      };
    } catch (error) {
      console.error('Error fetching stations:', error);
      return { stations: [], database_available: false };
    }
  }

  async getData(params) {
    try {
      const queryParams = new URLSearchParams();

      // Validate and add parameters
      if (params.station) queryParams.append('station', params.station);
      if (params.start_date) queryParams.append('start_date', params.start_date);
      if (params.end_date) queryParams.append('end_date', params.end_date);
      if (params.data_source) queryParams.append('data_source', params.data_source);

      // Support both parameter names for anomaly detection
      if (params.show_anomalies) queryParams.append('show_anomalies', params.show_anomalies);
      if (params.include_outliers) queryParams.append('include_outliers', params.include_outliers);

      if (params.limit) queryParams.append('limit', params.limit);

      const data = await this.request(`/api/data?${queryParams}`);
      return Array.isArray(data) ? data : [];
    } catch (error) {
      // Handle 404 errors gracefully - station may not have data for the requested period
      if (error instanceof ApiError && error.status === 404) {
        console.warn(`No data available for station ${params.station} in the requested period`);
        return [];
      }
      console.error('Error fetching data:', error);
      return [];
    }
  }

  async getDataBatch(stations, params) {
    try {
      const queryParams = new URLSearchParams();

      // Stations as comma-separated string
      if (Array.isArray(stations)) {
        queryParams.append('stations', stations.join(','));
      } else {
        queryParams.append('stations', stations);
      }

      // Add other parameters
      if (params.start_date) queryParams.append('start_date', params.start_date);
      if (params.end_date) queryParams.append('end_date', params.end_date);
      if (params.data_source) queryParams.append('data_source', params.data_source);

      // Support both parameter names for anomaly detection
      if (params.show_anomalies) queryParams.append('show_anomalies', params.show_anomalies);
      if (params.include_outliers) queryParams.append('include_outliers', params.include_outliers);

      console.log('[apiService] Batch request params:', Object.fromEntries(queryParams));

      const data = await this.request(`/api/data/batch?${queryParams}`);
      return Array.isArray(data) ? data : [];
    } catch (error) {
      // A timeout means the server is busy with this range: retrying per station only doubles the load
      if (error && error.message === 'Request cancelled') throw error;
      // Other failures (e.g. an older server without /api/data/batch): fall back to per-station requests
      console.warn('Batch endpoint failed, falling back to parallel requests:', error);
      return this.getDataParallel(stations, params);
    }
  }

  async getDataParallel(stations, params) {
    try {
      // Parallel fetching for individual stations
      const promises = stations.map(station =>
        this.getData({ ...params, station }).catch(err => {
          console.warn(`Failed to fetch data for ${station}:`, err);
          return []; // Return empty array for failed station
        })
      );

      const results = await Promise.all(promises);
      const allData = results.flat();

      return allData;
    } catch (error) {
      console.error('Parallel fetching failed:', error);
      return [];
    }
  }

  async getPredictions(params) {
    try {
      const queryParams = new URLSearchParams();
      
      if (params.stations) queryParams.append('stations', params.stations);
      if (params.model) queryParams.append('model', params.model);
      if (params.steps) queryParams.append('steps', params.steps);

      return await this.request(`/api/predictions?${queryParams}`);
    } catch (error) {
      console.error('Error fetching predictions:', error);
      return {};
    }
  }

  async getSeaForecast() {
    try {
      return await this.request('/api/sea-forecast');
    } catch (error) {
      console.error('Error fetching sea forecast:', error);
      return null;
    }
  }

  async getHealth() {
    try {
      return await this.request('/api/health');
    } catch (error) {
      console.error('Error checking health:', error);
      return { status: 'error', message: error.message };
    }
  }

  async getOutliers(params) {
    try {
      const queryParams = new URLSearchParams();

      if (params.station) queryParams.append('station', params.station);
      if (params.start_date) queryParams.append('start_date', params.start_date);
      if (params.end_date) queryParams.append('end_date', params.end_date);

      const data = await this.request(`/api/outliers?${queryParams}`);
      return {
        outliers: Array.isArray(data.outliers) ? data.outliers : [],
        total_records: data.total_records || 0,
        outliers_detected: data.outliers_detected || 0,
        outlier_percentage: data.outlier_percentage || 0
      };
    } catch (error) {
      console.error('Error fetching outliers:', error);
      return {
        outliers: [],
        total_records: 0,
        outliers_detected: 0,
        outlier_percentage: 0
      };
    }
  }

  async getOutliersOptimized(params) {
    try {
      const queryParams = new URLSearchParams();

      if (params.station) queryParams.append('station', params.station);
      if (params.start_date) queryParams.append('start_date', params.start_date);
      if (params.end_date) queryParams.append('end_date', params.end_date);
      if (params.use_cache !== undefined) queryParams.append('use_cache', params.use_cache);

      const data = await this.request(`/api/outliers/optimized?${queryParams}`);
      return {
        outliers: Array.isArray(data.outliers) ? data.outliers : [],
        total_records: data.total_records || 0,
        outliers_detected: data.outliers_detected || 0,
        outlier_percentage: data.outlier_percentage || 0,
        validation: data.validation || {},
        performance: data.performance || {}
      };
    } catch (error) {
      console.error('Error fetching optimized outliers:', error);
      return {
        outliers: [],
        total_records: 0,
        outliers_detected: 0,
        outlier_percentage: 0,
        validation: {},
        performance: {}
      };
    }
  }

  async refreshOutliersCache() {
    try {
      return await this.request('/api/outliers/refresh-cache', {
        method: 'POST'
      });
    } catch (error) {
      console.error('Error refreshing outliers cache:', error);
      return { success: false, error: error.message };
    }
  }

  async getOutliersMetrics() {
    try {
      return await this.request('/api/outliers/metrics');
    } catch (error) {
      console.error('Error fetching outliers metrics:', error);
      return {};
    }
  }

  // -------------------------------------------------------------------------
  // Calibration correction endpoints (admin only — enforced by the API).
  // Auth: the Cognito ID token is attached by auth/session.js to every API call.
  // Writes carry a request_id so a repeated request is never applied twice.
  // -------------------------------------------------------------------------

  _post(path, body) {
    return this.request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  }

  previewCalibration(params) {
    return this._post('/api/calibration/preview', params);
  }

  suggestCalibration(params) {
    return this._post('/api/calibration/suggest', params);
  }

  async commitCalibration(params, requestId) {
    const result = await this._post('/api/calibration/commit', { ...params, request_id: requestId });
    this.clearCache(); // show corrected data immediately
    return result;
  }

  async revertCalibration(station, requestId) {
    const result = await this._post('/api/calibration/revert', { station, request_id: requestId });
    this.clearCache();
    return result;
  }

  /** High/low tides per station from the validated series: { events, daily, method }. */
  getTides(stations, startDate, endDate) {
    const q = new URLSearchParams({ stations: stations.join(','), start_date: startDate, end_date: endDate });
    return this.request(`/api/tides?${q}`);
  }

  // --- "מפלס הים בישראל": annual means (everyone) + admin edits ---------------------------
  getSeaLevelIsrael() {
    return this.request('/api/sea-level-israel');
  }

  /** Admin: { action: set | approve | recompute | delete | history, sea, year, value?, status?, note? } */
  async updateAnnualSeaLevel(body) {
    const result = await this._post('/api/calibration/annual-sea-level', body);
    this.clearCache();
    return result;
  }

  // --- Website reports (admin only) -----------------------------------------------------
  // Plans (admin): premium = Cognito group "premium"
  listPremiumUsers() {
    return this.request('/api/admin/users/premium');
  }

  setUserPlan(email, plan) {
    return this._post('/api/admin/users/plan', { email, plan });
  }

  listReports() {
    return this.request('/api/reports');
  }

  generateReport({ kind, year, month }) {
    return this._post('/api/reports/generate', month ? { kind, year, month } : { kind, year });
  }

  async downloadReport(name) {
    const res = await fetch(`${this.baseURL}/api/reports/download?${new URLSearchParams({ name })}`);
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    const link = document.createElement('a');
    if ((res.headers.get('content-type') || '').includes('application/json')) {
      const { url } = await res.json();
      link.href = url;
    } else {
      link.href = URL.createObjectURL(await res.blob());
    }
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    if (link.href.startsWith('blob:')) setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  /** Editor data: every raw sample of the window with its correction state (raw, offset, deleted). */
  calibrationSamples(params) {
    return this._post('/api/calibration/samples', params);
  }

  calibrationReferences(params) {
    return this._post('/api/calibration/references', params);
  }

  suggestCalibrationGap(params) {
    return this._post('/api/calibration/suggest-gap', params);
  }

  calibrationHistory(station) {
    return this._post('/api/calibration/history', station ? { station } : {});
  }

  /**
   * Server-side CSV/JSON export (architect: "S3 Bucket — Downloadable Exports").
   * AWS: the API stores the file in S3 and returns a short-lived URL. On-prem: the file streams back.
   */
  async exportData({ station, startDate, endDate, fmt = 'csv', series = 'validated' }) {
    const params = new URLSearchParams({ station, fmt, series });
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    const res = await fetch(`${this.baseURL}/api/export?${params}`);
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    const type = res.headers.get('content-type') || '';
    const link = document.createElement('a');
    if (type.includes('application/json') && fmt !== 'json') {
      const { url, filename } = await res.json();
      link.href = url;
      link.download = filename;
    } else {
      const blob = await res.blob();
      link.href = URL.createObjectURL(blob);
      const cd = res.headers.get('content-disposition') || '';
      link.download = (cd.match(/filename="([^"]+)"/) || [])[1] || `sea_level.${fmt}`;
    }
    document.body.appendChild(link);
    link.click();
    link.remove();
    // Release the in-memory file (a full-resolution export can be tens of MB).
    if (link.href.startsWith('blob:')) setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  // Cancel all active requests
  cancelAllRequests() {
    this.activeRequests.forEach(controller => controller.abort());
    this.activeRequests.clear();
  }

  // Clear cache
  clearCache() {
    this.cache.clear();
  }
}

const apiService = new ApiService();
export default apiService;