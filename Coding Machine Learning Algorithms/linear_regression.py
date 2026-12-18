# write your code here
import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_squared_error, r2_score


class CustomLinearRegression:
    def __init__(self, *, fit_intercept = True):
        self.fit_intercept = fit_intercept
        self.coefficient = None
        self.intercept = None

    def fit(self, X, y):
        """
        Compute linear regression coefficients and intercept

        :param X: vector of features
        :param y: vector of labels
        """
        size = X.shape[0]
        feature = X.copy().astype(float)
        if self.fit_intercept:
            feature = np.hstack( [np.ones((size, 1)), feature] )

        target = y.copy().reshape(y.size,1)

        mat = feature.T @ feature
        mat_inv = np.linalg.pinv( mat )

        theta = np.linalg.pinv(feature) @ target

        self.intercept = float(theta[0, 0]) if self.fit_intercept else 0
        self.coefficient = theta[1:].ravel() if self.fit_intercept else theta.ravel()

    def predict(self, X):
        """
        Predict the target following the feature given in X
        :param X: vector of features
        :return: vector of predicted values
        """

        return (self.intercept + (X @ self.coefficient)).ravel()

    def r2_score(self, y, y_pred):
        y_mean = np.mean(y)
        quot = np.sum( (y - y_pred)**2 ) / np.sum( (y - y_mean)**2 )
        return float(1 - quot)

    def rmse(self, y, y_pred):
        n = len(y)
        return float(np.sqrt( 1/n * np.sum( (y - y_pred)**2 )))

    def score(self, X, y):

        y_pred = self.predict(X)
        print({
            "Intercept": self.intercept,
            "Coefficient": self.coefficient,
            "R2": self.r2_score(y, y_pred),
            "RMSE" : self.rmse(y, y_pred)
        })

    def precision(self, X, y):
        model = LinearRegression(fit_intercept=True)
        model.fit(X, y)

        model_y_predict = model.predict(X)
        y_pred = self.predict(X)

        diff_intercept = self.intercept - float(model.intercept_)
        diff_coefficient = self.coefficient.ravel() - model.coef_
        diff_r2 =  self.r2_score(y, y_pred) - r2_score(y, model_y_predict)
        diff_rmse =  self.rmse(y, y_pred) - float(np.sqrt(mean_squared_error(y, model_y_predict)))

        print({
            "Intercept": diff_intercept,
            "Coefficient": diff_coefficient,
            "R2": diff_r2,
            "RMSE": diff_rmse
        })







if __name__ == '__main__':
    f1 = [2.31, 7.07, 7.07, 2.18, 2.18, 2.18, 7.87, 7.87, 7.87, 7.87]
    f2 = [65.2, 78.9, 61.1, 45.8, 54.2, 58.7, 96.1, 100.0, 85.9, 94.3]
    f3 = [15.3, 17.8, 17.8, 18.7, 18.7, 18.7, 15.2, 15.2, 15.2, 15.2]
    y = [24.0, 21.6, 34.7, 33.4, 36.2, 28.7, 27.1, 16.5, 18.9, 15.0]

    X = np.column_stack([f1, f2, f3])
    y = np.array(y)

    model = CustomLinearRegression(fit_intercept=True)
    model.fit(X, y)

    model.precision(X, y)