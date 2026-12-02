CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O2 -pthread -I./include
LDFLAGS = -pthread

SRC_DIR = src
INC_DIR = include
OBJ_DIR = obj
BIN_DIR = bin
TEST_DIR = tests

SRCS = $(wildcard $(SRC_DIR)/*.cpp)
OBJS = $(patsubst $(SRC_DIR)/%.cpp, $(OBJ_DIR)/%.o, $(SRCS))

TEST_SRCS = $(wildcard $(TEST_DIR)/*.cpp)
TEST_OBJS = $(patsubst $(TEST_DIR)/%.cpp, $(OBJ_DIR)/tests_%.o, $(TEST_SRCS))
NON_MAIN_OBJS = $(filter-out $(OBJ_DIR)/main.o, $(OBJS))

TARGET = $(BIN_DIR)/proxy_server
TEST_TARGET = $(BIN_DIR)/test_runner

.PHONY: all clean test dirs

all: dirs $(TARGET)

dirs:
	@mkdir -p $(OBJ_DIR) $(BIN_DIR)

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(OBJ_DIR)/tests_%.o: $(TEST_DIR)/%.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(TARGET): $(OBJS)
	$(CXX) $(OBJS) -o $@ $(LDFLAGS)
	@echo "Built $(TARGET) successfully."

$(TEST_TARGET): dirs $(NON_MAIN_OBJS) $(TEST_OBJS)
	$(CXX) $(NON_MAIN_OBJS) $(TEST_OBJS) -o $@ $(LDFLAGS)
	@echo "Built $(TEST_TARGET) successfully."

test: $(TEST_TARGET)
	@echo "Running tests..."
	./$(TEST_TARGET)

clean:
	rm -rf $(OBJ_DIR) $(BIN_DIR)
