#include "proxy_server.hpp"
#include <iostream>
#include <csignal>
#include <memory>

static std::unique_ptr<ProxyServer> g_server;

void signal_handler(int signum) {
    std::cout << "\n[Main] Caught signal " << signum << ". Initiating shutdown..." << std::endl;
    if (g_server) {
        g_server->stop();
    }
}

int main(int argc, char* argv[]) {
    std::string config_path = "config/proxy.conf";
    for (int i = 1; i < argc; ++i) {
        if (std::string(argv[i]) == "-c" && i + 1 < argc) {
            config_path = argv[i + 1];
            break;
        }
    }

    ProxyConfig config = ProxyConfig::loadFromFile(config_path);

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-c" && i + 1 < argc) {
            ++i;
        } else if (arg == "-p" && i + 1 < argc) {
            config.port = std::stoi(argv[++i]);
        } else if (arg == "-t" && i + 1 < argc) {
            config.worker_threads = std::stoi(argv[++i]);
        } else if (arg == "--origin-host" && i + 1 < argc) {
            config.origin_host = argv[++i];
        } else if (arg == "--origin-port" && i + 1 < argc) {
            config.origin_port = std::stoi(argv[++i]);
        } else if (arg == "--allow-external") {
            config.allow_external_origins = true;
        } else if (arg == "-h" || arg == "--help") {
            std::cout << "Usage: " << argv[0] << " [options]\n"
                      << "  -c <file>            Path to configuration file (default: config/proxy.conf)\n"
                      << "  -p <port>            Port number to listen on (default: 8080)\n"
                      << "  -t <threads>         Worker thread pool count (default: 8)\n"
                      << "  --origin-host <ip>   Origin server host/IP (e.g. Laptop 3 IP)\n"
                      << "  --origin-port <port> Origin server port (default: 9000)\n"
                      << "  --allow-external     Allow forwarding to external non-LAN hosts\n"
                      << "  -h, --help           Show this help message\n";
            return 0;
        }
    }

    signal(SIGPIPE, SIG_IGN);
    signal(SIGINT, signal_handler);
    signal(SIGTERM, signal_handler);

    g_server = std::make_unique<ProxyServer>(config);
    if (!g_server->start()) {
        std::cerr << "[Main] Failed to start proxy server." << std::endl;
        return 1;
    }

    return 0;
}
