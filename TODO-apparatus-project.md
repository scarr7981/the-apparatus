# TODO: Apparatus - Chain-Reviewed Coder Project

## For: Simon
## Priority: High
## Status: Planning

## Project Overview
Create the Apparatus - a standalone project implementing a chain-reviewed coding system based on the methodologies outlined in:
- `DeepSeek-Coder-v2.md` - Code review implementation using DeepSeek
- `README.md` - Multi-model orchestration for comprehensive code review

## Core Requirements

### 1. Multi-Model Review Pipeline
- Implement the chain review methodology with specialized models:
  - **Security Review** (DeepSeek-Coder-v2)
  - **Logic Review** (StarCoder or equivalent)
  - **Performance Review** (CodeLlama or equivalent)
  - **Style Review** (Codestral or equivalent)
  - **Synthesis** (GPT-4 or Claude for final consolidation)

### 2. Review Strategies
Implement all three review strategies from chain-review.md:
- **Sequential Chain**: Each model reviews and improves based on previous feedback
- **Parallel Consensus**: All models review simultaneously, then synthesize
- **Adversarial Review**: Models actively find flaws in each other's suggestions

### 3. Core Features
- [ ] FastAPI backend for review API
- [ ] Support for multiple programming languages
- [ ] Configurable review criteria and weights
- [ ] Score tracking and improvement metrics
- [ ] Iterative refinement until consensus reached (variance < 2.0)
- [ ] Comprehensive logging and audit trail

### 4. Local Deployment Options
- [ ] Docker containerization for easy deployment
- [ ] Support for both local models (Ollama) and API-based models
- [ ] Configurable model endpoints and parameters
- [ ] Resource management for concurrent reviews

### 5. API Endpoints
```python
POST /review/code        # Submit code for review
POST /review/compare     # Compare multiple code implementations
POST /review/iterate     # Iterative improvement until consensus
GET  /review/{id}        # Get review results
GET  /models/status      # Check model availability
```

### 6. Output Format
- Individual model reviews with scores and feedback
- Synthesized recommendations
- Final improved code
- Confidence metrics
- Performance benchmarks

## Technical Stack
- **Backend**: Python 3.11+ with FastAPI
- **Models**: Ollama for local models, API clients for cloud models
- **Queue**: Redis or RabbitMQ for async processing
- **Database**: PostgreSQL for storing reviews and metrics
- **Deployment**: Docker + Docker Compose

## Success Criteria
1. Code quality scores improve by at least 3-4 points through review iterations
2. Security vulnerabilities detected with 95%+ accuracy
3. Performance optimizations identified and implemented
4. Style consistency across all reviewed code
5. Sub-5 minute review time for typical code submissions

## Next Steps
1. Create new repository: `chain-review-coder`
2. Set up project structure with FastAPI boilerplate
3. Implement model abstraction layer for swappable models
4. Build sequential chain review as MVP
5. Add parallel and adversarial strategies
6. Create comprehensive test suite with vulnerable code examples
7. Deploy as containerized service

## Reference Implementation
The project should follow the architecture patterns from:
- Security-focused review logic from DeepSeek-Coder-v2.md
- Multi-model orchestration from chain-review.md
- Local deployment strategy from Loal-vision.md

## Notes
- This should be a completely separate project from Trowel
- Focus on making it a reusable service that could be integrated into various development workflows
- Consider open-sourcing once stable