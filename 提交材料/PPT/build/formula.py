import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
matplotlib.rcParams['mathtext.fontset']='cm'
C='#123E8C'
F={
 'f_lesson':[r'$\sigma_t = s_{j^{*}},\qquad j^{*} = \min\,\{\, j : \mathrm{done}(\kappa(s_j)) = 0 \,\}$',
             r'$\mathcal{G}_t = \{\, g \in \mathcal{G}_k : \mu(g) = \kappa(\sigma_t) \,\}$'],
 'f_mastery':[r'$m \;\leftarrow\; m + \alpha_e\,(o_e - m)$',
              r'$\mathrm{unlock}(\tau) = \mathbf{1}\,[\, m_\tau \geq \theta \,],\quad \theta = 0.6$'],
 'f_retrieval':[r'$r(q,c) = \cos(\mathbf{z}_q,\mathbf{z}_c) + \min\,(\,0.3,\; 0.08\,|\Gamma(q)\cap\Gamma(h_c)| + 0.02\,|\Gamma(q)\cap\Gamma(b_c)|\,)$'],
}
for name,lines in F.items():
    fig=plt.figure(figsize=(12,0.9*len(lines)))
    for i,l in enumerate(lines):
        fig.text(0.0, 1-(i+0.5)/len(lines), l, fontsize=26, color=C, va='center', ha='left')
    fig.savefig(f'{name}.png',dpi=300,transparent=True,bbox_inches='tight',pad_inches=0.05)
    plt.close(fig)
    from PIL import Image; print(name, Image.open(f'{name}.png').size)
