# Self-Directed Study Journal: Mathematics & Computer Science Foundations
**Candidate:** Devendra Kataria  
**Focus:** Linear Algebra, Graph Theory, Spatial Graph Convolutions, Numerical Optimization, and Algorithmic Complexity in Automated Analytical Chemistry.

---

## Module 1: Linear Algebra for Machine Learning

### 1. Vector Spaces, Projections, and Least Squares
To solve computational problems on continuous chromatographic signals, we project raw signals onto lower-dimensional subspaces.

*   **Subspaces & Bases:** A set of vectors $V = \{\mathbf{v}_1, \dots, \mathbf{v}_k\} \in \mathbb{R}^n$ forms a subspace if it is closed under vector addition and scalar multiplication. The vectors are linearly independent if:
    $$\sum_{i=1}^k c_i \mathbf{v}_i = \mathbf{0} \implies c_1 = c_2 = \dots = c_k = 0$$
*   **Orthogonal Projections:** Projecting a vector $\mathbf{y} \in \mathbb{R}^n$ onto a subspace spanned by the columns of matrix $\mathbf{A} \in \mathbb{R}^{n \times k}$ (where $\mathbf{A}$ has full column rank) minimizes the Euclidean distance $\|\mathbf{y} - \mathbf{A}\mathbf{x}\|_2$. The projection matrix $\mathbf{P}$ is defined as:
    $$\mathbf{P} = \mathbf{A}(\mathbf{A}^\top \mathbf{A})^{-1}\mathbf{A}^\top$$
    The projected vector is $\hat{\mathbf{y}} = \mathbf{P}\mathbf{y}$. The residual vector $\mathbf{r} = \mathbf{y} - \hat{\mathbf{y}}$ is orthogonal to the column space of $\mathbf{A}$:
    $$\mathbf{A}^\top (\mathbf{y} - \mathbf{A}\mathbf{x}) = \mathbf{0} \implies \mathbf{A}^\top \mathbf{A}\mathbf{x} = \mathbf{A}^\top \mathbf{y}$$
    This yields the **normal equations** used in linear regression and curve-fitting algorithms:
    $$\mathbf{x} = (\mathbf{A}^\top \mathbf{A})^{-1}\mathbf{A}^\top \mathbf{y}$$

### 2. Eigenvalues, Eigenvectors, and Matrix Diagonalization
Spectral methods decompose matrices into principal components, transforming graph coordinate spaces.

*   **Eigenvalue Equation:** For a square matrix $\mathbf{M} \in \mathbb{R}^{n \times n}$, a scalar $\lambda$ and a non-zero vector $\mathbf{v}$ are an eigenvalue and eigenvector pair if:
    $$\mathbf{M}\mathbf{v} = \lambda \mathbf{v} \implies (\mathbf{M} - \lambda \mathbf{I})\mathbf{v} = \mathbf{0}$$
    To find $\lambda$, we solve the characteristic equation:
    $$\det(\mathbf{M} - \lambda \mathbf{I}) = 0$$
*   **Spectral Theorem for Symmetric Matrices:** If $\mathbf{M}$ is a symmetric real matrix ($\mathbf{M} = \mathbf{M}^\top$), then:
    1.  All eigenvalues of $\mathbf{M}$ are real.
    2.  Eigenvectors corresponding to distinct eigenvalues are orthogonal.
    3.  $\mathbf{M}$ can be orthogonally diagonalized:
        $$\mathbf{M} = \mathbf{Q}\mathbf{\Lambda}\mathbf{Q}^\top$$
        where $\mathbf{Q}$ is an orthogonal matrix of eigenvectors ($\mathbf{Q}^\top \mathbf{Q} = \mathbf{I}$) and $\mathbf{\Lambda}$ is a diagonal matrix of eigenvalues.

---

## Module 2: Graph Theory & Graph Neural Networks (GNNs)

### 1. Adjacency, Degree, and Laplacian Matrices
A chromatography run with overlapping peaks is modeled as an undirected graph $G = (V, E)$. Scan slices are represented as nodes $v_i \in V$, and edges $e_{ij} \in E$ connect temporally adjacent scans within a proximity threshold: $|t_i - t_j| < \theta_p$.

*   **Adjacency Matrix ($\mathbf{A}$):**
    $$A_{ij} = \begin{cases} 1 & \text{if } (v_i, v_j) \in E \\\\ 0 & \text{otherwise} \end{cases}$$
*   **Degree Matrix ($\mathbf{D}$):** A diagonal matrix representing the number of connections for each node:
    $$D_{ii} = d_i = \sum_{j=1}^n A_{ij}$$
*   **Unnormalized Graph Laplacian ($\mathbf{L}$):** Represents the discrete Laplace operator on graphs:
    $$\mathbf{L} = \mathbf{D} - \mathbf{A}$$
    For any node feature vector $\mathbf{x} \in \mathbb{R}^n$, the quadratic form is:
    $$\mathbf{x}^\top \mathbf{L} \mathbf{x} = \frac{1}{2} \sum_{i,j=1}^n A_{ij} (x_i - x_j)^2 \ge 0$$
    This proves that $\mathbf{L}$ is a symmetric, positive semi-definite matrix, meaning its eigenvalues are real and non-negative: $0 = \lambda_1 \le \lambda_2 \le \dots \le \lambda_n$.
*   **Symmetric Normalized Graph Laplacian ($\mathbf{L}_{\text{sym}}$):** Normalizes the node degrees to prevent scaling explosions:
    $$\mathbf{L}_{\text{sym}} = \mathbf{D}^{-1/2} \mathbf{L} \mathbf{D}^{-1/2} = \mathbf{I} - \mathbf{D}^{-1/2} \mathbf{A} \mathbf{D}^{-1/2}$$
    The elements are:
    $$(\mathbf{L}_{\text{sym}})_{ij} = \begin{cases} 1 & \text{if } i = j \text{ and } d_i \neq 0 \\\\ -\frac{1}{\sqrt{d_i d_j}} & \text{if } (v_i, v_j) \in E \\\\ 0 & \text{otherwise} \end{cases}$$
    The eigenvalues of $\mathbf{L}_{\text{sym}}$ are bounded within the range $[0, 2]$.

### 2. Graph Convolutional Networks (GCN) Propagation Math
The spatial Graph Convolutional Network (Kipf & Welling) applies a localized first-order approximation of spectral graph convolutions.

*   **The Renormalization Trick:** Spectral convolutions suffer from numerical instability and exploding/vanishing gradients when stacking multiple layers because the eigenvalues of $\mathbf{I} + \mathbf{D}^{-1/2}\mathbf{A}\mathbf{D}^{-1/2}$ are in the range $[0, 2]$. To solve this, we add self-loops to each node:
    $$\tilde{\mathbf{A}} = \mathbf{A} + \mathbf{I}_N$$
    $$\tilde{\mathbf{D}}_{ii} = \tilde{d}_i = \sum_{j} \tilde{A}_{ij} = d_i + 1$$
*   **GCN Layer Equation (Matrix Form):**
    $$\mathbf{H}^{(l+1)} = \sigma \left( \tilde{\mathbf{D}}^{-1/2} \tilde{\mathbf{A}} \tilde{\mathbf{D}}^{-1/2} \mathbf{H}^{(l)} \mathbf{W}^{(l)} \right)$$
    where $\mathbf{H}^{(l)}$ is the activation matrix at layer $l$, $\mathbf{W}^{(l)}$ is the trainable weight matrix, and $\sigma$ is an activation function (ReLU).
*   **GCN Element-Wise Message Passing Formula:**
    $$\mathbf{h}_i^{(l+1)} = \sigma \left( \mathbf{W}^{(l)} \sum_{j \in \mathcal{N}(i) \cup \{i\}} \frac{1}{\sqrt{\tilde{d}_i \tilde{d}_j}} \mathbf{h}_j^{(l)} \right)$$
    *   *Aggregate:* Features $\mathbf{h}_j^{(l)}$ from the neighborhood $\mathcal{N}(i)$ and self-loop are aggregated.
    *   *Normalize:* The sum is normalized by the geometric mean of the node degrees: $\frac{1}{\sqrt{\tilde{d}_i \tilde{d}_j}}$.
    *   *Transform:* The normalized representation is multiplied by the weight matrix $\mathbf{W}^{(l)}$.

### 3. GCN Over-smoothing and Structural Mitigations
When stacking multiple GCN layers, the node representations tend to converge to the same average value, a phenomenon called **over-smoothing**.

*   **Mathematical Cause:** Repeated multiplication by the normalized adjacency matrix $\tilde{\mathbf{D}}^{-1/2} \tilde{\mathbf{A}} \tilde{\mathbf{D}}^{-1/2}$ acts as a low-pass filter, smoothing the signal. As $l \to \infty$, the node representations converge to the stationary state of a random walk, making them proportional to the square root of the node degrees:
    $$\mathbf{h}_i^{(\infty)} \propto \sqrt{\tilde{d}_i}$$
*   **Architectural Solutions:**
    1.  **Restrict Depth:** Limit GCN architectures to exactly 2 layers ($L=2$), which isolates message passing to local co-elution neighborhoods.
    2.  **Residual Skip-Connections:** Inject the original node features $\mathbf{X}$ directly into deeper layers:
        $$\mathbf{H}^{(l+1)} = \sigma \left( \tilde{\mathbf{D}}^{-1/2} \tilde{\mathbf{A}} \tilde{\mathbf{D}}^{-1/2} \mathbf{H}^{(l)} \mathbf{W}^{(l)} \right) + \mathbf{H}^{(l)}$$
    3.  **Graph Edge Dropout:** Randomly drop edges during training to prevent dominant hub nodes from over-smoothing the graph.

---

## Module 3: Preprocessing & Numerical Optimization Math

### 1. Asymmetric Least Squares (Whittaker Smoothing)
Whittaker baseline correction filters out low-frequency noise (column bleed) without distorting peak shapes by minimizing a penalized objective function:

$$\min_{\mathbf{z}} S(\mathbf{z}) = \sum_{i=1}^M w_i (y_i - z_i)^2 + \lambda \sum_{i=3}^M (\Delta^2 z_i)^2$$

where $y_i$ is the raw signal, $z_i$ is the estimated baseline, $\lambda$ is the smoothness parameter, and $\Delta^2$ is the second-order difference operator ($\Delta^2 z_i = z_i - 2z_{i-1} + z_{i-2}$).

*   **Matrix Formulation:**
    $$S(\mathbf{z}) = (\mathbf{y} - \mathbf{z})^\top \mathbf{W} (\mathbf{y} - \mathbf{z}) + \lambda \mathbf{z}^\top \mathbf{D}_2^\top \mathbf{D}_2 \mathbf{z}$$
    where $\mathbf{W} = \text{diag}(\mathbf{w})$ is a diagonal weight matrix and $\mathbf{D}_2 \in \mathbb{R}^{(M-2) \times M}$ is the second-order difference matrix:
    $$\mathbf{D}_2 = \begin{bmatrix} 
    1 & -2 & 1 & 0 & \dots & 0 \\
    0 & 1 & -2 & 1 & \dots & 0 \\
    \vdots & & \ddots & \ddots & \ddots & \vdots \\
    0 & \dots & 0 & 1 & -2 & 1 
    \end{bmatrix}$$
*   **Derivation of the Linear System:**
    To find the minimum, we set the gradient of $S(\mathbf{z})$ with respect to $\mathbf{z}$ to zero:
    $$\nabla_{\mathbf{z}} S(\mathbf{z}) = -2\mathbf{W}(\mathbf{y} - \mathbf{z}) + 2\lambda \mathbf{D}_2^\top \mathbf{D}_2 \mathbf{z} = \mathbf{0}$$
    $$\mathbf{W}\mathbf{y} - \mathbf{W}\mathbf{z} = \lambda \mathbf{D}_2^\top \mathbf{D}_2 \mathbf{z} \implies \left( \mathbf{W} + \lambda \mathbf{D}_2^\top \mathbf{D}_2 \right) \mathbf{z} = \mathbf{W}\mathbf{y}$$

*   **Banded Sparse Matrix Solver Mechanics:**
    The matrix $\mathbf{D}_2^\top \mathbf{D}_2$ is a symmetric pentadiagonal matrix:
    $$\mathbf{D}_2^\top \mathbf{D}_2 = \begin{bmatrix}
    1 & -2 & 1 & 0 & \dots & 0 \\
    -2 & 5 & -4 & 1 & \dots & 0 \\
    1 & -4 & 6 & -4 & 1 & \dots \\
    0 & 1 & -4 & 6 & -4 & 1 \\
    \dots & & & \ddots & \ddots & \dots 
    \end{bmatrix}$$
    Because $\mathbf{W}$ is diagonal, the coefficient matrix $\mathbf{A} = \mathbf{W} + \lambda \mathbf{D}_2^\top \mathbf{D}_2$ is also pentadiagonal.
    *   *Cholesky Factorization:* Instead of inverting $\mathbf{A}$ (which would yield a dense matrix and scale as $O(M^3)$), we decompose $\mathbf{A}$ into lower and upper triangular matrices:
        $$\mathbf{A} = \mathbf{L} \mathbf{L}^\top$$
        For a banded matrix with bandwidth $p = 2$ (pentadiagonal), the factor $\mathbf{L}$ remains banded with the same bandwidth.
    *   *Forward and Back Substitution:*
        1.  Solve $\mathbf{L}\mathbf{v} = \mathbf{W}\mathbf{y}$ (forward substitution).
        2.  Solve $\mathbf{L}^\top \mathbf{z} = \mathbf{v}$ (back substitution).
    This banded Cholesky solver computes the baseline in $O(M)$ time and memory.

*   **Asymmetric Weight Iteration:**
    We initialize $w_i = 1.0$ for all $i$. After solving the linear system to find $\mathbf{z}$, we update the weights:
    $$w_i = \begin{cases} p & \text{if } y_i > z_i \\\\ 1-p & \text{if } y_i \le z_i \end{cases}$$
    Setting $p = 0.01$ penalizes positive deviations (the chromatography peaks) very lightly, forcing the baseline $\mathbf{z}$ to fit only the valleys (noise floor) of the raw signal. We repeat this solve-update loop exactly 10 times to achieve convergence.

---

## Module 4: Computational Complexity & Big-O Analysis

Understanding algorithm complexity is essential to deploy data processing pipelines on resource-constrained hardware (e.g. 16GB RAM CPU-only local laptops).

### 1. Sparse Whittaker ALS Baseline Correction
*   **Dense Matrix Solver (Naive):** Constructing dense $M \times M$ matrices and using standard solvers (Gaussian elimination) requires:
    *   *Time Complexity:* $O(M^3)$ operations. For $M = 18,000$ points, $M^3 \approx 5.83 \times 10^{12}$ operations (taking hours).
    *   *Space Complexity:* $O(M^2)$ memory storage. $18,000^2 \times 8 \text{ bytes} \approx 2.59 \text{ GB}$ of RAM.
*   **Banded Sparse Matrix Solver (Implemented):** Storing only the non-zero diagonals of the pentadiagonal coefficient matrix and applying banded Cholesky factorization requires:
    *   *Time Complexity:* $O(M)$ operations. Linear scaling. For $M = 18,000$ points, solving takes $< 20\text{ms}$ on a local CPU.
    *   *Space Complexity:* $O(M)$ memory storage (storing only 3 diagonals, consuming $< 500\text{ KB}$ of RAM).

### 2. Graph Convolutional Network (GCN) Message Passing
*   **Time Complexity:**
    $$\mathcal{O}\left( L \cdot |V| \cdot d_{\text{in}} \cdot d_{\text{out}} + L \cdot |E| \cdot d_{\text{out}} \right)$$
    where $L$ is the number of GCN layers ($L=2$), $|V|$ is the number of nodes (scan slices in overlapping clusters), $|E|$ is the number of edges (overlapping time points), $d_{\text{in}}$ is the input feature dimension (100 mass channels), and $d_{\text{out}}$ is the hidden dimension (32).
    *   *Linear Scaling:* Since GCN deconvolution runs locally on isolated co-eluting subgraphs rather than the entire chromatogram, $|V|$ remains small (typically $|V| \le 1,500$ and $|E| \le 4,000$), ensuring execution times remain under 12 seconds on local CPUs.
*   **Space Complexity:** $\mathcal{O}(|V| \cdot d_h + |E|)$, storing only the hidden features and edge lists.

### 3. Dynamic Time Warping (DTW) Alignment
*   **Unconstrained DTW (Naive):** Aligning two raw chromatograms of length $N_1$ and $N_2$ requires computing the complete cumulative cost matrix:
    *   *Time & Space Complexity:* $O(N_1 \cdot N_2)$. For raw runs with $N_1 \approx 18,000$ scans, $N_1 \cdot N_2 \approx 3.24 \times 10^8$ float comparisons, which takes $> 45\text{ seconds}$ and causes API read timeouts.
*   **Downsampled Sakoe-Chiba Constrained DTW (Implemented):**
    1.  **Downsampling:** Linear interpolation downsamples raw signals onto a regular 1,000-point grid, reducing lengths to $N = 1,000$.
    2.  **Sakoe-Chiba Window constraint ($w$):** Restricts the warping search path to a diagonal band of width $w = 15$ seconds:
        $$|i - j| \le w$$
    *   *Time & Space Complexity:* $O(N \cdot w)$.
    *   *Performance Gain:* Shrinks computation matrix from $3.24 \times 10^8$ to $1.5 \times 10^4$ operations. Execution speed is cut to **110ms** (a 300x speedup), preserving high-alignment accuracy.

### 4. Parallelized Batch Querying (Spectral Matching)
*   **Sequential Batch Querying (Naive):** Running matching queries for $B$ batches of size $S$ sequentially scales as:
    *   *Time Complexity:* $\mathcal{O}(B \cdot T_{\text{RTT}})$
    where $T_{\text{RTT}}$ is the network round-trip time plus LLM token generation time (typically 5 to 10 seconds per batch). For $B = 17$ batches, this takes $17 \times 9\text{s} \approx 153\text{ seconds}$ (over 2.5 minutes), which bottlenecks Stage 3 and locks FastAPI worker threads.
*   **Parallel ThreadPoolExecutor Querying (Implemented):** Running $B$ batches concurrently using a worker pool of size $W \approx B$:
    *   *Time Complexity:* $\mathcal{O}\left( \frac{B}{W} \cdot T_{\text{RTT}} \right) \approx \mathcal{O}(T_{\text{RTT}})$
    *   *Performance Gain:* Dispatches all 17 queries concurrently. Since the local proxy load-balances across 23 rotated developer accounts, the aggregate rate limit (345 RPM) prevents throttling. Total matching time is cut from **153 seconds** to **35 seconds** (a 4x speedup).
