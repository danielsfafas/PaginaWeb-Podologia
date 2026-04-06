import axios from 'axios';

const API = process.env.REACT_APP_BACKEND_URL + '/api';

const getHeaders = () => {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
};

// Products
export const getProducts = async (activeOnly = true) => {
  const response = await axios.get(`${API}/products?active_only=${activeOnly}`);
  return response.data;
};

export const getProduct = async (id) => {
  const response = await axios.get(`${API}/products/${id}`);
  return response.data;
};

export const createProduct = async (product) => {
  const response = await axios.post(`${API}/admin/products`, product, { headers: getHeaders() });
  return response.data;
};

export const updateProduct = async (id, product) => {
  const response = await axios.put(`${API}/admin/products/${id}`, product, { headers: getHeaders() });
  return response.data;
};

export const deleteProduct = async (id) => {
  const response = await axios.delete(`${API}/admin/products/${id}`, { headers: getHeaders() });
  return response.data;
};

export const uploadProductImage = async (id, file) => {
  const formData = new FormData();
  formData.append('file', file);
  const response = await axios.post(`${API}/admin/products/${id}/image`, formData, {
    headers: { ...getHeaders(), 'Content-Type': 'multipart/form-data' }
  });
  return response.data;
};

// Appointments
export const getAvailableSlots = async (date) => {
  const response = await axios.get(`${API}/available-slots?date=${date}`);
  return response.data;
};

export const createAppointment = async (appointment) => {
  const response = await axios.post(`${API}/appointments`, appointment);
  return response.data;
};

export const getAppointments = async (status = null) => {
  const url = status ? `${API}/appointments?status=${status}` : `${API}/appointments`;
  const response = await axios.get(url, { headers: getHeaders() });
  return response.data;
};

export const updateAppointment = async (id, data) => {
  const response = await axios.put(`${API}/admin/appointments/${id}`, data, { headers: getHeaders() });
  return response.data;
};

// Reviews
export const getReviews = async (approvedOnly = true) => {
  const response = await axios.get(`${API}/reviews?approved_only=${approvedOnly}`);
  return response.data;
};

export const getAllReviews = async (status = null) => {
  const url = status ? `${API}/admin/reviews?status=${status}` : `${API}/admin/reviews`;
  const response = await axios.get(url, { headers: getHeaders() });
  return response.data;
};

export const createReview = async (review) => {
  const response = await axios.post(`${API}/reviews`, review);
  return response.data;
};

export const updateReview = async (id, data) => {
  const response = await axios.put(`${API}/admin/reviews/${id}`, data, { headers: getHeaders() });
  return response.data;
};

export const deleteReview = async (id) => {
  const response = await axios.delete(`${API}/admin/reviews/${id}`, { headers: getHeaders() });
  return response.data;
};

// Schedule
export const getSchedule = async () => {
  const response = await axios.get(`${API}/schedule`);
  return response.data;
};

export const updateSchedule = async (schedule) => {
  const response = await axios.put(`${API}/admin/schedule`, schedule, { headers: getHeaders() });
  return response.data;
};

export const getCalendarExceptions = async () => {
  const response = await axios.get(`${API}/calendar-exceptions`);
  return response.data;
};

export const createCalendarException = async (exception) => {
  const response = await axios.post(`${API}/admin/calendar-exceptions`, exception, { headers: getHeaders() });
  return response.data;
};

export const deleteCalendarException = async (id) => {
  const response = await axios.delete(`${API}/admin/calendar-exceptions/${id}`, { headers: getHeaders() });
  return response.data;
};

// Clinic Info
export const getClinicInfo = async () => {
  const response = await axios.get(`${API}/clinic-info`);
  return response.data;
};

export const updateClinicInfo = async (info) => {
  const response = await axios.put(`${API}/admin/clinic-info`, info, { headers: getHeaders() });
  return response.data;
};

// Stats
export const getAdminStats = async () => {
  const response = await axios.get(`${API}/admin/stats`, { headers: getHeaders() });
  return response.data;
};
