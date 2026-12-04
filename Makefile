.PHONY: test demo eval results tsan
test:
	python3 -m pytest -q
demo:
	python3 -m demo.run_demo
eval:
	python3 -m tools.eval_explain 12
results:
	python3 -m tools.make_results
tsan:
	g++ -std=c++17 -O1 -g -fsanitize=thread -pthread -o /tmp/ring_tsan setarch $(shell uname -m) -R runtime/test_ring_tsan.cpp && /tmp/ring_tsan
