/** Python API(api/index.py)는 /api/py/* 로 부른다. 로컬 개발 때는 uvicorn(8000)으로 넘긴다. */
const nextConfig = {
  rewrites: async () => [
    {
      source: "/api/py/:path*",
      destination:
        process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000/api/py/:path*" : "/api/",
    },
  ],
};
export default nextConfig;
