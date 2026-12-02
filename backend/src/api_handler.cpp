#include "api_handler.hpp"
#include "metrics.hpp"
#include <fstream>
#include <sstream>

std::string ApiHandler::get_mime_type(const std::string& path) {
    if (path.rfind(".html") != std::string::npos) return "text/html";
    if (path.rfind(".css") != std::string::npos) return "text/css";
    if (path.rfind(".js") != std::string::npos) return "application/javascript";
    if (path.rfind(".json") != std::string::npos) return "application/json";
    if (path.rfind(".png") != std::string::npos) return "image/png";
    if (path.rfind(".jpg") != std::string::npos || path.rfind(".jpeg") != std::string::npos) return "image/jpeg";
    if (path.rfind(".svg") != std::string::npos) return "image/svg+xml";
    if (path.rfind(".ico") != std::string::npos) return "image/x-icon";
    return "text/plain";
}

std::string ApiHandler::read_file(const std::string& filepath) {
    std::ifstream file(filepath, std::ios::binary);
    if (!file.is_open()) return "";
    std::ostringstream ss;
    ss << file.rdbuf();
    return ss.str();
}

bool ApiHandler::handle_api_request(const HttpRequest& req, HttpResponse& out_res) {
    out_res.version = "HTTP/1.1";
    out_res.set_header("Access-Control-Allow-Origin", "*");
    out_res.set_header("Access-Control-Allow-Methods", "GET");
    out_res.set_header("Access-Control-Allow-Headers", "Content-Type");
    out_res.set_header("Content-Type", "application/json");

    if (req.path == "/api/health") {
        out_res.status_code = 200;
        out_res.status_text = "OK";
        std::ostringstream json;
        json << "{\n"
             << "  \"status\": \"healthy\",\n"
             << "  \"uptime_seconds\": " << MetricsEngine::instance().get_uptime_seconds() << "\n"
             << "}";
        out_res.body = json.str();
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    if (req.path == "/api/stats") {
        out_res.status_code = 200;
        out_res.status_text = "OK";
        out_res.body = MetricsEngine::instance().to_json_string();
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    if (req.path == "/api/cache") {
        out_res.status_code = 200;
        out_res.status_text = "OK";
        out_res.body = cache_mgr_.get_entries_json();
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    if (req.path == "/api/workers") {
        size_t active_w = MetricsEngine::instance().get_active_workers();
        out_res.status_code = 200;
        out_res.status_text = "OK";
        std::ostringstream json;
        json << "{\n"
             << "  \"total_workers\": " << config_.worker_threads << ",\n"
             << "  \"active_workers\": " << active_w << ",\n"
             << "  \"idle_workers\": " << (config_.worker_threads > static_cast<int>(active_w) ? config_.worker_threads - static_cast<int>(active_w) : 0) << ",\n"
             << "  \"queue_length\": " << thread_pool_.get_queue_size() << ",\n"
             << "  \"queue_capacity\": " << thread_pool_.get_queue_capacity() << ",\n"
             << "  \"avg_queue_wait_ms\": " << thread_pool_.get_avg_queue_wait_ms() << ",\n"
             << "  \"rejected_tasks\": " << thread_pool_.get_rejected_tasks() << "\n"
             << "}";
        out_res.body = json.str();
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    if (req.path == "/api/cache/clear") {
        cache_mgr_.clear();
        out_res.status_code = 200;
        out_res.status_text = "OK";
        out_res.body = "{\"status\": \"ok\", \"message\": \"Cache cleared successfully\"}";
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    out_res.status_code = 404;
    out_res.status_text = "Not Found";
    out_res.body = "{\"status\": \"error\", \"message\": \"API endpoint not found\"}";
    out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
    out_res.is_valid = true;
    return true;
}

bool ApiHandler::handle_static_request(const HttpRequest& req, HttpResponse& out_res) {
    std::string rel_path = req.path;
    if (rel_path == "/" || rel_path.empty()) {
        rel_path = "/index.html";
    }

    if (rel_path.find("..") != std::string::npos) {
        out_res.status_code = 403;
        out_res.status_text = "Forbidden";
        out_res.body = "403 Forbidden";
        out_res.set_header("Content-Type", "text/plain");
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    std::string filepath = config_.static_dir + rel_path;
    std::string content = read_file(filepath);
    if (content.empty()) {
        content = read_file("../frontend" + rel_path);
    }
    if (content.empty()) {
        content = read_file("./frontend" + rel_path);
    }

    if (content.empty()) {
        out_res.status_code = 404;
        out_res.status_text = "Not Found";
        out_res.body = "404 Not Found: Static resource " + req.path + " not found.";
        out_res.set_header("Content-Type", "text/plain");
        out_res.set_header("Content-Length", std::to_string(out_res.body.size()));
        out_res.is_valid = true;
        return true;
    }

    out_res.status_code = 200;
    out_res.status_text = "OK";
    out_res.body = content;
    out_res.set_header("Content-Type", get_mime_type(rel_path));
    out_res.set_header("Content-Length", std::to_string(content.size()));
    out_res.set_header("Cache-Control", "no-cache");
    out_res.is_valid = true;
    return true;
}
