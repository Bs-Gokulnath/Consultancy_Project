// Single unified FastAPI backend
const API_URL = process.env.NEXT_PUBLIC_API_URL;

// Auth / Admin API fetch (includes JWT token)
export const apiFetch = async (url: string, options: any = {}) => {
  const token = typeof window !== 'undefined' ? localStorage.getItem('token') : null;

  const res = await fetch(`${API_URL}${url}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
      ...options.headers,
    },
    ...options,
  });

  return res.json();
};

// Dashboard / Analytics API fetch (no auth token needed)
export const dashboardFetch = async (url: string, options: any = {}) => {
  const res = await fetch(`${API_URL}/api/analytics${url}`, {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
    ...options,
  });

  return res.json();
};
