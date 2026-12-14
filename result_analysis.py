import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.optimize import curve_fit
from scipy.ndimage import gaussian_filter1d


class CurveFitter:
    def __init__(self):
        self.a0 = -0.1
        self.k0 = 0.1

    def func_on(self, x, a, k):
        return  a*(1-np.exp(-k*x))

    def func_off(self, x, a, k):
        return a*np.exp(-k*x)-a

    def fit_on(self, x, y):
        """x, y start from (0, 0)
        """
        parameters, _ = curve_fit(f=self.func_on, xdata=x, ydata=y, p0=[self.a0, self.k0])
        y_fit = self.func_on(x, a=parameters[0], k=parameters[1])
        return parameters, y_fit

    def fit_off(self, x, y):
        """x, y start from (0, 0)
        """
        parameters, _ = curve_fit(f=self.func_off, xdata=x, ydata=y, p0=[self.a0,self.k0])
        y_fit = self.func_off(x, a=parameters[0], k=parameters[1])
        return parameters, y_fit

    def plot_fit(self, x, y, y_fit):
        plt.plot(x, y, 'o', label="original")
        plt.plot(x, y_fit, '-', label='fitting')
        plt.legend()


def analysis(file_path, position_on, position_off):
    curve_fitter = CurveFitter()
    df = pd.read_excel(file_path, sheet_name="时序")

    time_col = "时间"
    binding_col = "质心位置"
    position_col = "孔位"

    df_on = df[df[position_col]==position_on].copy()

    timestampe = df_on.iloc[-1][time_col]
    df_after_on = df[df[time_col]>timestampe].copy()

    df_off = df_after_on[df_after_on[position_col]==position_off].copy()

    if len(df_on) == 0:
        return f"no data in df_on for position {position_on}"
    if len(df_off) == 0:
        return f"no data in df_off for position {position_off}"
    
    min_idx = np.argmin(df_on[binding_col])
    df_on = df_on.iloc[min_idx:]

    x_on = (df_on[time_col] - df_on[time_col].iloc[0]).values
    y_on = (df_on[binding_col] - df_on[binding_col].iloc[0]).values

    try:
        p_on, y_fit_on = curve_fitter.fit_on(x=x_on, y=y_on)
    except RuntimeError:
        return "cannot fit on"

    x_off = (df_off[time_col] - df_off[time_col].iloc[0]).values
    y_off = (df_off[binding_col] - df_off[binding_col].iloc[0]).values

    try:
        p_off, y_fit_off = curve_fitter.fit_off(x=x_off, y=y_off)
    except RuntimeError:
        return "cannot fit off"

    x_all = np.concatenate((x_on, x_off + x_on[-1]))
    y_all = np.concatenate((y_on, y_off + y_fit_on[-1]))
    y_fit_all = np.concatenate((y_fit_on, y_fit_off + y_fit_on[-1]))

    return (p_on[1], p_off[1]), (x_all, y_all, y_fit_all)


if __name__ == "__main__":
    a, _ = analysis(file_path="data/project/7.23(梯度)/results-250723-165541-50-ug-mL.xlsx", position_on="E4", position_off="E7")
    print(a)